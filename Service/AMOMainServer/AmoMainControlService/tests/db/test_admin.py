"""Exercise IF-03 administration and real PostgreSQL constraints in a disposable DB."""

import base64
import hashlib
from contextlib import ExitStack
from dataclasses import replace

import psycopg
import pytest
from fastapi.testclient import TestClient
from service_world import CARGO, RENT, TAXI, customer, seed

from amo_main_control.adapters.db.accounts import PgAccounts
from amo_main_control.adapters.http.app import create_app
from amo_main_control.application.auth import hash_password
from amo_main_control.runtime import build

ADMIN = dict(email='staff@example.test', password='fixture-only')
STAFF = dict(name='Ada', email='ada@example.test', password='test-only')


def login(client: TestClient, credentials: dict) -> dict[str, str]:
    """Return the header from a real bcrypt login."""
    response = client.post('/api/auth/login', json=credentials)
    assert response.status_code == 200
    return {'Authorization': 'Bearer ' + response.json()['token']}


@pytest.fixture
def authorized(database):
    settings = seed(database)
    with PgAccounts(database) as accounts:
        accounts.create_staff(
            ADMIN['email'], 'Manager', 'ADMIN', hash_password(ADMIN['password'])
        )
    return settings


def test_approval_revocation_menu_and_audit_survive_restart(authorized):
    with ExitStack() as stack:
        runtime = build(authorized, stack)
        client = stack.enter_context(TestClient(create_app(runtime.staff)))
        admin = login(client, ADMIN)
        me = client.get('/api/auth/me', headers=admin).json()
        assert not me['demo'] and 'password_hash' not in me
        path = '/api/auth/register/admin'
        assert client.post(path, json=STAFF).status_code == 201
        assert client.post(path, json=STAFF).status_code == 409
        assert client.post('/api/auth/login', json=STAFF).status_code == 401
        page = '/api/admin/members/page'
        assert client.get(page, headers=admin, params={'limit': 1}).json()['hasMore']
        rows = client.get(page, headers=admin, params={'q': 'Ada'}).json()['items']
        assert len(rows) == 1 and rows[0]['status'] == 'PENDING'
        review = '/api/admin/members/{}/approval'

        def apply(account_id, approved):
            return client.put(
                review.format(account_id), headers=admin, json={'approved': approved}
            )

        assert apply(me['id'], False).status_code == 403
        assert apply(rows[0]['id'], True).status_code == 200
        operator = login(client, STAFF)
        assert client.get(page, headers=operator).status_code == 403
        assert client.get('/api/operations/audit', headers=operator).status_code == 403
        assert (
            client.get('/api/browser/operations', headers=operator).status_code == 200
        )
        assert apply(rows[0]['id'], False).status_code == 200
        assert client.get('/api/menu', headers=operator).status_code == 401
        menu = '/api/admin/menu'
        item = client.get(menu, headers=admin).json()[0]
        item['labelEn'] = 'Fleet overview'
        assert (
            client.put(menu + '/overview', headers=admin, json=item).status_code == 200
        )
        assert (
            client.put(
                menu + '/menu',
                headers=admin,
                json={**item, 'key': 'menu', 'visible': False},
            ).status_code
            == 409
        )
    with ExitStack() as stack:
        client = stack.enter_context(
            TestClient(create_app(build(authorized, stack).staff))
        )
        client.headers.update(admin)
        assert client.get(menu).json()[0] == item
        audit = client.get('/api/operations/audit').json()
        assert (
            audit['matching'] == 3
            and audit['rows'][0]['action'] == 'MENU_UPDATED overview'
        )
        assert client.post('/api/auth/logout').status_code == 204
        assert client.get('/api/menu').status_code == 401


def test_one_time_desktop_grant_requires_active_source(authorized):
    with ExitStack() as stack:
        client = stack.enter_context(
            TestClient(create_app(build(authorized, stack).staff))
        )
        admin = login(client, ADMIN)
        verifier = 'z' * 43
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip('=')
        )
        path = '/api/auth/desktop/'

        def grant():
            response = client.post(
                path + 'authorize',
                headers=admin,
                json=dict(port=18091, challenge=challenge),
            )
            return dict(port=18091, verifier=verifier, code=response.json()['code'])

        good = grant()
        assert client.post(path + 'token', json=good).status_code == 200
        assert client.post(path + 'token', json=good).status_code == 401
        assert (
            client.post(path + 'token', json={**grant(), 'port': 18111}).status_code
            == 401
        )
        saved = grant()
        client.post('/api/auth/logout', headers=admin)
        assert client.post(path + 'token', json=saved).status_code == 401


def test_archives_include_all_services_and_traces(authorized):
    with ExitStack() as stack:
        runtime = build(replace(authorized, simulation=True, sim_ride_every_s=0), stack)
        phone = customer(runtime, stack)
        for ride in (TAXI, RENT, CARGO):
            assert phone.post('/api/rides', json=ride).status_code == 201
        for _ in range(20):
            runtime.simulator.step(1)
    with psycopg.connect(authorized.db_dsn) as conn:
        conn.execute(
            "INSERT INTO amo_trial_history(name,recorded_at,passed,total,latency_ms) VALUES ('sample',now(),1,2,8)"
        )
    with ExitStack() as stack:
        client = stack.enter_context(
            TestClient(create_app(build(authorized, stack).staff))
        )
        client.headers.update(login(client, ADMIN))
        path = '/api/operations/'
        for kind in ('events', 'commands', 'test-history', 'requests'):
            assert client.get(path + kind).json()['matching'] > 0
        archive = path + 'trip-history'
        assert client.get(archive, params={'limit': 1, 'offset': 5}).json() == {
            'rows': [],
            'matching': 3,
        }
        for service in ('ONE_WAY', 'RENT', 'CARGO'):
            data = client.get(
                archive,
                params={
                    'q': 'Test',
                    'serviceType': service,
                    'from': '2020-01-01T00:00:00Z',
                },
            ).json()
            assert data['matching'] == 1 and data['rows'][0]['serviceType'] == service
            request_id = data['rows'][0]['id']
            trace = client.get(f'{path}requests/{request_id}/route').json()
            assert trace['mapVersion'] == '0.3.0' and trace['frameId'] == 'amode-f17'
            assert trace['events'] and trace['segments']
        assert (
            client.get(archive, params={'until': '2000-01-01T00:00:00Z'}).json()[
                'matching'
            ]
            == 0
        )
