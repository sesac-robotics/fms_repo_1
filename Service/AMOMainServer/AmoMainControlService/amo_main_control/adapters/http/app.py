"""FastAPI app factory.

Route handlers are plain `def` functions; FastAPI runs them in a worker thread.
"""

from __future__ import annotations

import hmac
from typing import Annotated, Any

from fastapi import FastAPI, Header, HTTPException

from amo_main_control.application.ports import OperationsReader, SnapshotUnavailable


def create_app(
    operations: OperationsReader | None = None, dev_token: str = ''
) -> FastAPI:
    """`dev_token` guards the snapshot until Stage 5 adds real sessions.

    Without a token or a reader the snapshot stays closed (503).
    """
    app = FastAPI(title='AMoDE Main Control', version='0.1.0')

    @app.get('/api/health')
    def health() -> dict[str, str]:
        return {'status': 'UP'}

    @app.get('/api/operations')
    def snapshot(
        authorization: Annotated[str, Header()] = '',
    ) -> dict[str, Any]:
        if operations is None or not dev_token:
            raise HTTPException(503, 'OPERATIONS_NOT_CONFIGURED')
        expected = f'Bearer {dev_token}'
        if not hmac.compare_digest(authorization.encode(), expected.encode()):
            raise HTTPException(401, 'UNAUTHORIZED')
        try:
            return operations()
        except SnapshotUnavailable as error:
            raise HTTPException(503, 'DATABASE_UNAVAILABLE') from error

    return app
