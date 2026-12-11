"""Staff-only Google identity verification and single-use desktop sign-in."""

import os
import secrets
from base64 import urlsafe_b64encode
from hashlib import sha256
from threading import Lock
from time import monotonic
from typing import Annotated

import jwt
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from amo_main_control.adapters.db.accounts import PgAccounts
from amo_main_control.adapters.http.staff_routes import session_body
from amo_main_control.application.administration import Conflict, Row
from amo_main_control.application.auth import Account, AuthError, AuthService

_ISSUER = 'https://accounts.google.com'
_KEYS = jwt.PyJWKClient('https://www.googleapis.com/oauth2/v3/certs', timeout=5)
_CODE = r'^[A-Za-z0-9_-]{43}$'


class GoogleToken(BaseModel):
    credential: str = Field(min_length=1, max_length=8192)


class Desktop(BaseModel):
    port: int = Field(ge=1024, le=65535, strict=True)


class Authorization(Desktop):
    challenge: str = Field(pattern=_CODE)


class Exchange(Desktop):
    code: str = Field(pattern=_CODE)
    verifier: str = Field(pattern=r'^[A-Za-z0-9._~-]{43,128}$')


def google_identity(credential: str, client: str) -> tuple[str, str]:
    """Verify the signed ID token for this web client. Return subject and verified email."""
    try:
        key = _KEYS.get_signing_key_from_jwt(credential).key
        data = jwt.decode(
            credential,
            key,
            algorithms=['RS256'],
            audience=client,
            issuer=[_ISSUER, 'accounts.google.com'],
            options={'require': ['exp', 'iat', 'sub', 'email', 'email_verified']},
        )
    except (jwt.PyJWTError, ValueError, TypeError) as error:
        raise AuthError from error
    email = data['email']
    if (
        not data['sub']
        or data['email_verified'] is not True
        or not isinstance(email, str)
        or data.get('azp', client) != client
    ):
        raise AuthError
    return data['sub'], email.strip().lower()


def _linked(accounts: PgAccounts, subject: str) -> Account:
    with accounts.transaction() as conn:
        row = conn.execute(
            """
            SELECT a.id,a.email,a.name,a.role,a.status
            FROM amo_provider_links p JOIN amo_accounts owner ON owner.id=p.account_id
            JOIN amo_accounts a ON coalesce(a.google_passenger_id,a.id)=owner.id
            WHERE p.issuer=%s AND p.subject=%s AND owner.status='ACTIVE'
              AND a.role IN ('ADMIN','OPERATOR')
        """,
            (_ISSUER, subject),
        ).fetchone()
        if not row:
            raise AuthError
        return Account(*row)


def signin_router(auth: AuthService) -> APIRouter:
    """Keep codes in this process for at most 60 seconds. Restart invalidates them."""
    router = APIRouter(prefix='/api/auth')
    codes: dict[bytes, tuple[float, int, str, str]] = {}
    lock = Lock()
    accounts = auth.accounts
    client = os.getenv('AMO_GOOGLE_WEB_CLIENT_ID') or os.getenv('AMO_GOOGLE_CLIENT_ID')

    def provider() -> tuple[PgAccounts, str]:
        if not isinstance(accounts, PgAccounts) or not client:
            raise HTTPException(503, 'GOOGLE_NOT_CONFIGURED')
        return accounts, client

    @router.get('/google/config')
    def config() -> Row:
        return {'clientId': client if isinstance(accounts, PgAccounts) else None}

    @router.post('/google')
    def google(body: GoogleToken) -> Row:
        db, audience = provider()
        subject, _ = google_identity(body.credential, audience)
        return session_body(auth.issue(_linked(db, subject)))

    @router.post('/google/link')
    def link(body: GoogleToken, authorization: Annotated[str, Header()] = '') -> Row:
        _, account = auth.verify_session(authorization)
        db, audience = provider()
        subject, email = google_identity(body.credential, audience)
        if account.email != email:
            raise Conflict
        with db.transaction() as conn:
            changed = conn.execute(
                """
                INSERT INTO amo_provider_links(issuer,subject,account_id)
                SELECT %s,%s,id FROM amo_accounts WHERE id=%s AND google_passenger_id IS NULL
            """,
                (_ISSUER, subject, account.id),
            )
            if not changed.rowcount:
                raise Conflict
            conn.execute(
                """INSERT INTO amo_admin_audit(actor_id,member_id,action)
                            VALUES (%s,%s,'GOOGLE_LINKED')""",
                (account.id, account.id),
            )
        return {'googleLinked': True}

    @router.post('/desktop/authorize')
    def authorize(
        body: Authorization, authorization: Annotated[str, Header()] = ''
    ) -> Row:
        actor = auth.verify(authorization)
        code = secrets.token_urlsafe(32)
        with lock:
            now = monotonic()
            for key in [k for k, v in codes.items() if v[0] <= now]:
                del codes[key]
            if len(codes) >= 512:
                raise HTTPException(429, 'TOO_MANY_CODES')
            codes[sha256(code.encode()).digest()] = (
                now + 60,
                body.port,
                body.challenge,
                actor.session_id,
            )
        return {'code': code}

    @router.post('/desktop/token')
    def exchange(body: Exchange) -> Row:
        challenge = (
            urlsafe_b64encode(sha256(body.verifier.encode()).digest())
            .decode()
            .rstrip('=')
        )
        with lock:
            grant = codes.pop(sha256(body.code.encode()).digest(), None)
        if (
            not grant
            or grant[0] <= monotonic()
            or body.port != grant[1]
            or not secrets.compare_digest(challenge, grant[2])
        ):
            raise AuthError
        return session_body(auth.exchange(grant[3]))

    return router
