"""Startup, upgrade and presentation compatibility in a temporary PostgreSQL."""

import asyncio
from contextlib import ExitStack
from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from passenger_web import passenger_web
from pg_server import SEED, migrations
from service_world import CARGO, RENT, TAXI, ServiceWorld, customer, seed

from amo_main_control.adapters.ros.fleet import domains
from amo_main_control.application.records import Vehicle
from amo_main_control.application.store import Store
from amo_main_control.config import Settings
from amo_main_control.runtime import ConfigError, build


def test_upgrade_preserves_legacy_extensions_without_auto_dispatch(pg_server) -> None:
    name = f'upgrade_{uuid4().hex[:8]}'
    pg_server.admin(f'CREATE DATABASE {name}')
    database = pg_server.dsn(name)
    seeded_legacy = False
    with psycopg.connect(database) as conn:
        for script in migrations():
            if 'ADD COLUMN service_managed' in script:
                conn.execute(SEED)
                conn.execute("""
                    INSERT INTO service_requests
                    (id, user_id, idempotency_key, service_type, pickup_place_id,
                     destination_place_id, rental_duration_s, received_at, source_channel, status)
                    VALUES (101,1,'historic','RENT',1,NULL,1800,now(),'APP','COMPLETED'),
                           (102,1,'open','CARGO',2,3,NULL,now(),'APP','RECEIVED')
                """)
                seeded_legacy = True
            conn.execute(script)
    assert seeded_legacy
    settings = seed(database)
    with ExitStack() as stack:
        runtime = build(settings, stack)
        app = customer(runtime, stack)
        assert app.post('/api/rides', json=TAXI).status_code == 201
        _, cargo, rent = app.get('/api/me/trips').json()['trips']
        assert cargo['status'] == 'RECEIVED' and cargo['serviceType'] == 'CARGO'
        assert rent['destination'] is None and rent['rentalDurationS'] == 1800
        assert rent['status'] == 'COMPLETED' and rent['serviceType'] == 'RENT'
        assert runtime.staff.operations()['commands'] == []


def test_explicit_pg_simulation_completes_all_three_and_reopens(database):
    settings = seed(database)
    with ExitStack() as stack:
        runtime = build(replace(settings, simulation=True, sim_ride_every_s=0), stack)
        app = customer(runtime, stack)
        for body in (TAXI, RENT, CARGO):
            response = app.post('/api/rides', json=body)
            assert response.status_code == 201, response.text
        for _ in range(175):
            runtime.simulator.step(2)
            if all(
                r.status == 'COMPLETED' for r in runtime.fleet.store.requests.values()
            ):
                break
        else:
            pytest.fail('Simulated jobs did not finish')
        assert len(runtime.staff.operations()['requests']) == 3
    with ExitStack() as stack:
        runtime = build(settings, stack)
        app = customer(runtime, stack)
        rows = app.get('/api/me/trips').json()['trips']
        assert {r['serviceType'] for r in rows} == {'ONE_WAY', 'RENT', 'CARGO'}
        assert all(r['status'] == 'COMPLETED' for r in rows)
        assert rows[1]['rentalRemainingS'] is not None
        assert (
            app.post('/api/rides', json={**TAXI, 'idempotencyKey': 'offline'}).json()[
                'ride'
            ]['status']
            == 'WAITING_DISPATCH'
        )
    with psycopg.connect(database) as conn:
        assert conn.execute(
            "SELECT count(*) FROM trips WHERE status='COMPLETED'"
        ).fetchone() == (3,)


def test_local_vehicle_opt_in_requires_distinct_registered_domains():
    store = Store()
    store.vehicles = {1: Vehicle(1, 'TEST-01'), 2: Vehicle(2, 'TEST-02')}
    assert domains('TEST-01:91,TEST-02:92', store) == {'TEST-01': 91, 'TEST-02': 92}
    for bad in ('', 'TEST-01:91', 'TEST-01:91,TEST-02:91', 'TEST-01:91,TEST-02:400'):
        with pytest.raises(ValueError):
            domains(bad, store)
    with ExitStack() as stack, pytest.raises(ConfigError):
        build(Settings(ros_vehicles='TEST-01:91', simulation=True), stack)


def test_non_scripted_services_cross_the_customer_gateway(database, monkeypatch):
    async def verify(world):
        async with passenger_web(world.runtime, monkeypatch) as app:
            signed = await app.post(
                '/api/auth/login',
                json={'email': 'p1@example.test', 'password': 'private'},
            )
            app.headers['Authorization'] = 'Bearer ' + signed.json()['token']
            booked = await app.post('/api/rides', json=RENT)
            assert booked.status_code == 201
            ride = booked.json()['ride']
            world.request = int(ride['id'])
            world.arrive()
            world.vision('BOARDING')
            selected = await app.post(
                '/api/rides/rental/destination',
                json={'requestId': ride['id'], 'destination': 'S3'},
            )
            assert selected.json()['ride']['destination'] == 'S3'
            world.arrive()
            returned = await app.post(
                '/api/rides/rental/return', json={'requestId': ride['id']}
            )
            assert returned.json()['ride']['rentalReturnRequested']
            world.vision('ALIGHTING')
            assert (await app.post('/api/rides', json=CARGO)).status_code == 201
            history = (await app.get('/api/me/trips')).json()['trips']
            assert history[0]['serviceType'] == 'CARGO'
            assert history[1]['status'] == 'COMPLETED'
            assert (
                await app.post('/internal/cargo/observations', json={})
            ).status_code == 404

    with ExitStack() as stack:
        asyncio.run(verify(ServiceWorld(database, stack)))
