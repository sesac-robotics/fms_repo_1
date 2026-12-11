"""Run the browser allowlist over IF-03, without credentials for the classroom."""

import asyncio
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from staff import sign_in, staff_app

from amo_main_control.adapters.db.accounts import PgAccounts
from amo_main_control.adapters.http.app import create_app
from amo_main_control.adapters.tcp.gateway import FMS_ROUTES, TcpGateway, routes
from amo_main_control.application.auth import hash_password
from amo_main_control.config import Settings
from amo_main_control.runtime import build

REVIEW = '/api/admin/demo/scenarios'


def test_demo_review_is_scoped_to_admin_and_rejects_stale_reset():
    app, accounts = staff_app()
    accounts.add('a@example.test', 'A', 'ADMIN', 'test-only')
    accounts.add('b@example.test', 'B', 'ADMIN', 'test-only')
    with TestClient(app) as api:
        assert api.get(REVIEW, headers=sign_in(api)).status_code == 403
        first = sign_in(api, 'a@example.test', 'test-only')
        second = sign_in(api, 'b@example.test', 'test-only')
        assert len(api.get(REVIEW, headers=first).json()['plans']) == 2
        body = dict(id=str(uuid4()), plan='TAXI_APPLIED')
        runs = REVIEW + '/runs'
        path = runs + '/' + body['id']
        assert api.post(runs, headers=first, json=body).status_code == 200
        assert api.get(path, headers=second).status_code == 404
        step = path + '/steps/INITIAL_OCCUPY'
        assert (
            api.post(path + '/steps/ALIGHT', headers=first, json={}).status_code == 409
        )
        assert api.post(step, headers=first, json={}).status_code == 200
        assert len(api.post(runs, headers=first, json=body).json()['events']) == 1
        assert api.post(path + '/reset', headers=first, json={}).json()['closed']
        assert api.post(step, headers=first, json={}).status_code == 409
        clear = REVIEW + '/history/reset'
        assert (
            api.post(clear, headers=first, json=dict(runs=1, steps=0)).status_code
            == 409
        )
        assert (
            api.post(clear, headers=first, json=dict(runs=1, steps=1)).status_code
            == 200
        )
        assert api.get(REVIEW + '/history', headers=first).json()['runs'] == []


def test_regular_browser_is_separate_from_commands_and_demo(
    database, monkeypatch, tmp_path
):
    web = Path(__file__).resolve().parents[4] / 'WebServer/AmoWebService'
    monkeypatch.syspath_prepend(str(web))
    from admin_gateway import attach_admin

    (tmp_path / 'index.html').write_text('admin', encoding='utf-8')
    login = dict(email='admin@example.test', password='test-only')
    with PgAccounts(database) as accounts:
        accounts.create_staff(
            login['email'], 'Test', 'ADMIN', hash_password(login['password'])
        )

    async def browse(staff):
        listener = TcpGateway(create_app(staff), routes(FMS_ROUTES), '127.0.0.1', 0)
        await listener.start()
        try:
            app = FastAPI()
            attach_admin(app, listener.port, tmp_path)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url='http://localhost'
            ) as api:
                assert (await api.get('/desktop-sign-in')).text == 'admin'
                assert (await api.get('/api/auth/me')).status_code == 401
                assert (
                    await api.get('/api/menu', headers={'host': 'bad.test'})
                ).status_code == 400
                session = await api.post('/api/auth/login', json=login)
                assert session.headers['cache-control'] == 'no-store'
                api.headers['Authorization'] = 'Bearer ' + session.json()['token']
                assert not (await api.get('/api/operations')).json()['demo']
                page = '/api/admin/members/page'
                assert (await api.get(page, params={'q': 'other'})).json()[
                    'items'
                ] == []
                assert (
                    len((await api.get(page, params={'q': 'Test'})).json()['items'])
                    == 1
                )
                assert (await api.get(REVIEW)).status_code == 404
                assert (await api.get('/api/me/trips')).status_code == 404
                assert (await api.post('/api/vehicles/1/stop')).status_code == 405
                assert (
                    await api.post('/api/signals/SIG-01/commands')
                ).status_code == 405
                assert (await api.post('/api/auth/logout')).status_code == 204
                assert (await api.get('/api/operations')).status_code == 401
        finally:
            await listener.close()

    with ExitStack() as stack:
        settings = Settings(db_dsn=database, jwt_secret='test-secret-' * 4)
        asyncio.run(browse(build(settings, stack).staff))
