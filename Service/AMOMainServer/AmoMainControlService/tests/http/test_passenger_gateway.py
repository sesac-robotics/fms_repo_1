"""Exercise Android's HTTP shapes through the real TCP gateway and PostgreSQL."""

import asyncio
from contextlib import ExitStack
from datetime import UTC, datetime

import httpx
import psycopg
from passenger_web import passenger_web

from amo_main_control.application.auth import hash_password
from amo_main_control.config import Settings
from amo_main_control.runtime import build

PASSWORD = 'integration test only'
CALL = {
    'pickup': 'S1',
    'destination': 'S2',
    'idempotencyKey': 'android-attempt',
    'calledAt': '2026-12-10T01:00:00Z',
}


def _seed(database: str) -> None:
    password_hash = hash_password(PASSWORD)
    with psycopg.connect(database) as conn:
        for ident in (1, 2):
            conn.execute(
                'INSERT INTO amo_accounts'
                ' (email, name, password_hash, role, status, profile_user_id)'
                " VALUES (%s, %s, %s, 'PASSENGER', 'ACTIVE', %s)",
                (
                    f'passenger{ident}@example.test',
                    f'Passenger {ident}',
                    password_hash,
                    ident,
                ),
            )
        conn.execute(
            'INSERT INTO amo_accounts (email, name, password_hash, role, status)'
            " VALUES ('staff@example.test', 'Staff', %s, 'ADMIN', 'ACTIVE')",
            (password_hash,),
        )


def test_android_login_and_ride_cross_the_gateway(database, monkeypatch):
    _seed(database)
    settings = Settings(
        db_dsn=database, jwt_secret='integration-tests-key-' * 2, simulation=True
    )

    async def run(runtime):
        async with passenger_web(runtime, monkeypatch) as app:
            assert (await app.get('/api/health')).status_code == 200
            assert (await app.post('/api/rides', json=CALL)).status_code == 401
            assert (
                await app.post(
                    '/api/auth/login',
                    json={
                        'email': 'staff@example.test',
                        'password': PASSWORD,
                    },
                )
            ).status_code == 401
            assert (
                await app.post(
                    '/api/auth/login',
                    json={
                        'email': 'passenger1@example.test',
                        'password': 'wrong',
                    },
                )
            ).status_code == 401
            first, second = [await _login(app, ident) for ident in (1, 2)]
            staff = runtime.staff.auth.login('staff@example.test', PASSWORD)
            assert (
                await app.post(
                    '/api/rides',
                    json=CALL,
                    headers={
                        'Authorization': f'Bearer {staff.token}',
                    },
                )
            ).status_code == 401
            created = await app.post('/api/rides', json=CALL, headers=first)
            assert created.status_code == 201, created.text
            for service in ('RENT', 'CARGO'):
                body = {**CALL, 'serviceType': service}
                if service == 'RENT':
                    body.pop('destination')
                    body['rentalDurationS'] = 60
                denied = await app.post('/api/rides', json=body, headers=first)
                assert denied.status_code == 409
                assert denied.json()['detail'] == 'IDEMPOTENCY_CONFLICT'
            ride = created.json()['ride']
            assert (ride['pickup'], ride['destination']) == ('S1', 'S2')
            assert datetime.fromisoformat(ride['calledAt']) == datetime(
                2026, 12, 10, 1, tzinfo=UTC
            )
            assert ride['receivedAt']
            replay = await app.post('/api/rides', json=CALL, headers=first)
            assert replay.json()['ride']['id'] == ride['id']
            conflict = await app.post(
                '/api/rides', json={**CALL, 'destination': 'S3'}, headers=first
            )
            assert conflict.status_code == 409
            assert (await app.get('/api/me/trips', headers=first)).json() == {
                'trips': [ride]
            }
            assert ride['vehiclePosition'] is None
            sim = runtime.simulator
            sim.step(0)
            sim.step(sim.settings.board_s)
            sim.step(0.1)
            (active,) = (await app.get('/api/me/trips', headers=first)).json()['trips']
            assert active['vehiclePosition']['mapId'] == 'amode-f17'
            assert active['vehiclePosition']['mapVersion'] == '0.3.0'
            assert 'passengerName' not in active
            assert (await app.get('/api/me/trips', headers=second)).json() == {
                'trips': []
            }
            assert (await app.get('/api/operations', headers=first)).status_code == 404
            assert (
                await app.post('/api/auth/logout', headers=first)
            ).status_code == 204
            assert (await app.get('/api/auth/me', headers=first)).status_code == 401
            with psycopg.connect(database) as conn:
                rows = conn.execute(
                    'SELECT user_id, called_at FROM service_requests'
                ).fetchall()
            assert rows == [(1, datetime(2026, 12, 10, 1, tzinfo=UTC))]

    with ExitStack() as stack:
        asyncio.run(run(build(settings, stack)))


async def _login(app: httpx.AsyncClient, ident: int) -> dict[str, str]:
    signed = await app.post(
        '/api/auth/login',
        json={
            'email': f'passenger{ident}@example.test',
            'password': PASSWORD,
        },
    )
    assert signed.status_code == 200
    payload = signed.json()
    assert payload['user']['role'] == 'PASSENGER'
    assert payload['user']['profileUserId'] == ident
    assert payload['expiresAt']
    return {'Authorization': f'Bearer {payload["token"]}'}
