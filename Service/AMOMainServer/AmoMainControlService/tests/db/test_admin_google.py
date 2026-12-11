"""Test signed Google claims and linked staff identities without a Google account."""

from contextlib import ExitStack
from time import time
from types import SimpleNamespace

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from fastapi.testclient import TestClient
from service_world import seed

from amo_main_control.adapters.db.accounts import PgAccounts
from amo_main_control.adapters.http import staff_signin
from amo_main_control.adapters.http.app import create_app
from amo_main_control.application.auth import AuthError, hash_password
from amo_main_control.runtime import build

AUDIENCE = 'web.apps.example.test'
EMAIL = 'manager@example.test'


@pytest.fixture
def sign(monkeypatch):
    key = generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        staff_signin._KEYS,
        'get_signing_key_from_jwt',
        lambda token: SimpleNamespace(key=key.public_key()),
    )

    def token(**overrides):
        claims = dict(
            iss='https://accounts.google.com',
            aud=AUDIENCE,
            sub='staff-id',
            email=EMAIL,
            email_verified=True,
            exp=int(time()) + 180,
            iat=int(time()),
        )
        return jwt.encode({**claims, **overrides}, key, algorithm='RS256')

    return token


def test_wrong_client_unverified_and_expired_identities_are_rejected(sign):
    assert staff_signin.google_identity(sign(), AUDIENCE) == ('staff-id', EMAIL)
    for change in (
        dict(aud='other'),
        dict(azp='unexpected'),
        dict(email_verified=False),
        dict(exp=10),
        dict(iss='https://example.test'),
    ):
        with pytest.raises(AuthError):
            staff_signin.google_identity(sign(**change), AUDIENCE)


def test_staff_sign_in_needs_a_verified_link(database, monkeypatch, sign):
    settings = seed(database)
    monkeypatch.setenv('AMO_GOOGLE_WEB_CLIENT_ID', AUDIENCE)
    with PgAccounts(database) as accounts:
        accounts.create_staff(EMAIL, 'Staff', 'ADMIN', hash_password('test password'))
    with psycopg.connect(database) as conn:
        passenger = conn.execute("""
            INSERT INTO amo_provider_links(issuer,subject,account_id)
            SELECT 'https://accounts.google.com','passenger-id',id
            FROM amo_accounts WHERE profile_user_id=1 RETURNING account_id
        """).fetchone()[0]
    with ExitStack() as stack:
        client = stack.enter_context(
            TestClient(create_app(build(settings, stack).staff))
        )
        path = '/api/auth/google'
        credential = {'credential': sign()}
        assert client.post(path, json=credential).status_code == 401
        auth = client.post(
            '/api/auth/desktop/login', json=dict(email=EMAIL, password='test password')
        )
        headers = {'Authorization': 'Bearer ' + auth.json()['token']}
        wrong = {'credential': sign(email='other@example.test')}
        assert (
            client.post(path + '/link', headers=headers, json=wrong).status_code == 409
        )
        assert (
            client.post(path + '/link', headers=headers, json=credential).status_code
            == 200
        )
        assert client.post(path, json=credential).json()['account']['role'] == 'ADMIN'
        substitute = {'credential': sign(sub='other-subject')}
        assert client.post(path, json=substitute).status_code == 401
        rider = {'credential': sign(sub='passenger-id', email='p1@example.test')}
        assert client.post(path, json=rider).status_code == 401
        grant = f'/api/admin/members/{passenger}/google-operator'
        assert client.put(grant, headers=headers).status_code == 200
        operator = client.post(path, json=rider).json()['account']
        assert operator['role'] == 'OPERATOR' and operator['id'] != passenger
        assert client.put(grant, headers=headers).status_code == 409
