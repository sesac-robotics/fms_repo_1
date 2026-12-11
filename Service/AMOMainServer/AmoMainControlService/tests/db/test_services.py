"""PostgreSQL lifecycles with independent client, cargo and passenger evidence."""

from contextlib import ExitStack
from datetime import timedelta

import psycopg
import pytest
from service_world import CARGO, CARGO_KEY, RENT, TAXI, ServiceWorld, customer, seed

from amo_main_control.domain.cargo import CargoStep
from amo_main_control.runtime import build

DESTINATION = '/api/rides/rental/destination'
RETURN = '/api/rides/rental/return'
OBSERVE = '/internal/cargo/observations'


@pytest.fixture
def world(database):
    with ExitStack() as stack:
        yield ServiceWorld(database, stack)


def test_no_link_queues_all_services_and_preserves_history(database) -> None:
    settings = seed(database)
    for _ in range(2):
        with ExitStack() as stack:
            runtime = build(settings, stack)
            assert runtime.fleet is None and runtime.simulator is None
            app = customer(runtime, stack)
            for body in (TAXI, RENT, CARGO):
                response = app.post('/api/rides', json=body)
                assert response.status_code == 201, response.text
                assert response.json()['ride']['status'] == 'WAITING_DISPATCH'
            rides = app.get('/api/me/trips').json()['trips']
            assert [r['serviceType'] for r in rides] == ['CARGO', 'RENT', 'ONE_WAY']
            assert runtime.staff.operations()['commands'] == []
            assert (
                customer(runtime, stack, 2).get('/api/me/trips').json()['trips'] == []
            )


def test_rental_handover_destination_and_return_survive_restart(world, database):
    world.book(RENT)
    body = dict(requestId=str(world.request), destination='S2')
    other = customer(world.runtime, world.sessions, 2)
    assert other.post(DESTINATION, json=body).status_code == 404
    assert world.app.post(DESTINATION, json=body).status_code == 409
    world.arrive()
    world.vision('BOARDING')
    assert world.history()['destination'] is None
    world.clock.advance(12)
    world.restart()
    assert world.history()['rentalRemainingS'] == 48
    assert world.app.post(DESTINATION, json=body).status_code == 200
    sent = len(world.link.sent)
    assert world.app.post(DESTINATION, json=body).status_code == 200
    assert len(world.link.sent) == sent
    assert world.app.post('/api/rides', json=RENT).status_code == 201
    assert world.history()['destination'] == 'S2'
    world.link.pump()
    world.vision('ALIGHTING', 409)
    assert world.app.post(RETURN, json=dict(requestId=world.request)).status_code == 200
    world.restart()
    assert world.history()['rentalReturnRequested']
    world.vision('ALIGHTING', 409)
    world.arrive()
    world.vision('ALIGHTING')
    world.clock.advance(65)
    world.restart()
    assert world.history()['rentalRemainingS'] == 48
    assert world.history()['status'] == 'COMPLETED'
    with psycopg.connect(database) as conn:
        assert conn.execute('SELECT status, elapsed_s FROM trips').fetchone() == (
            'COMPLETED',
            12,
        )


def test_customer_can_request_return_after_arriving(world, database):
    world.book(RENT)
    world.arrive()
    world.vision('BOARDING')
    body = dict(requestId=world.request, destination='S2')
    assert world.app.post(DESTINATION, json=body).status_code == 200
    world.arrive()
    assert world.history()['servicePhase'] == 'RETURN_WAIT'
    assert not world.history()['rentalReturnRequested']
    world.vision('ALIGHTING', 409)
    for _ in range(2):
        assert (
            world.app.post(RETURN, json=dict(requestId=world.request)).status_code
            == 200
        )
    world.vision('ALIGHTING')
    world.vision('ALIGHTING')
    assert world.history()['status'] == 'COMPLETED'
    with psycopg.connect(database) as conn:
        assert conn.execute(
            """SELECT check_kind FROM passenger_checks
            WHERE checked_at IS NOT NULL AND result = 'CONFIRMED' ORDER BY id"""
        ).fetchall() == [('BOARDING',), ('ALIGHTING',)]


def test_expired_rental_without_destination_waits_for_alighting(world):
    world.book(RENT)
    world.arrive()
    world.vision('BOARDING')
    world.clock.advance(61)
    world.restart()
    assert world.history()['rentalRemainingS'] == 0
    assert world.history()['status'] == 'IN_PROGRESS'
    body = dict(requestId=world.request, destination='S2')
    assert world.app.post(DESTINATION, json=body).status_code == 409
    world.vision('ALIGHTING')
    assert world.history()['status'] == 'COMPLETED'


def test_cargo_requires_fresh_ordered_confirmations_and_restores_cart(world, database):
    world.book(CARGO)
    headers = {'X-AMO-Cargo-Key': CARGO_KEY}
    for step, place, drive in (
        (CargoStep.LOAD, 'CARGO_LOAD', True),
        (CargoStep.COUPLE, 'CARGO_LOAD', False),
        (CargoStep.LOADED_PROFILE, 'CARGO_LOAD', False),
        (CargoStep.PICKUP, 'S1', True),
        (CargoStep.DELIVERY, 'S2', True),
        (CargoStep.DECOUPLE, 'CARGO_UNLOAD', True),
        (CargoStep.NORMAL_PROFILE, 'CARGO_UNLOAD', False),
    ):
        body = dict(
            vehicleId=world.vehicle,
            dispatchId=world.dispatch,
            cartId='C-1',
            place=place,
            step=step,
            observationKey=step,
            observedAt=world.clock().isoformat(),
        )
        if drive:
            assert (
                world.internal.post(OBSERVE, json=body, headers=headers).status_code
                == 409
            )
            world.arrive()
        world.restart()
        assert world.internal.post(OBSERVE, json=body).status_code == 401
        bad = {**body, 'observedAt': (world.clock() - timedelta(seconds=9)).isoformat()}
        assert (
            world.internal.post(OBSERVE, json=bad, headers=headers).status_code == 409
        )
        if step != CargoStep.LOAD:
            bad = {**body, 'cartId': 'C-2'}
            assert (
                world.internal.post(OBSERVE, json=bad, headers=headers).status_code
                == 409
            )
        response = world.internal.post(OBSERVE, json=body, headers=headers)
        assert response.status_code == 204, (step, response.text)
        world.link.pump()
        world.restart()
        assert (
            world.internal.post(OBSERVE, json=body, headers=headers).status_code == 204
        )
    assert world.history()['status'] == 'COMPLETED'
    with psycopg.connect(database) as conn:
        assert conn.execute(
            """SELECT cart_ref, result_code FROM cargo_jobs
            WHERE attached_at IS NOT NULL AND profile_applied_at IS NOT NULL
            AND detached_at IS NOT NULL AND closed_at IS NOT NULL"""
        ).fetchall() == [('C-1', 'COMPLETED')]
