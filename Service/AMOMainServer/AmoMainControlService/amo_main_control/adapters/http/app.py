"""FastAPI app factory.

Separate app instances serve internal HTTP, staff TCP and passenger TCP.
Each listener has its own route list and credentials. Route handlers are
plain `def` functions; FastAPI runs them in a worker thread.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.errors import UniqueViolation

from amo_main_control.adapters.db.accounts import AccountsUnavailable
from amo_main_control.adapters.http.admin_routes import admin_router
from amo_main_control.adapters.http.passenger_routes import (
    PassengerApi,
    passenger_router,
)
from amo_main_control.adapters.http.review_routes import review_router
from amo_main_control.adapters.http.staff_routes import StaffApi, staff_router
from amo_main_control.adapters.http.staff_signin import signin_router
from amo_main_control.adapters.mock.accounts import MemoryAccounts
from amo_main_control.application.administration import Conflict, Forbidden
from amo_main_control.application.auth import AuthError
from amo_main_control.application.operator_service import OperatorRefused
from amo_main_control.application.ports import SnapshotUnavailable
from amo_main_control.application.ride_service import (
    IdempotencyConflict,
    NotFound,
    RideError,
    UnsupportedService,
)

_ERRORS: tuple[tuple[type[Exception], int, str | None], ...] = (
    (Forbidden, 403, 'ADMIN_REQUIRED'),
    (Conflict, 409, 'CHANGE_CONFLICT'),
    (UniqueViolation, 409, 'DUPLICATE'),
    (AuthError, 401, 'UNAUTHORIZED'),
    (AccountsUnavailable, 503, 'DATABASE_UNAVAILABLE'),
    (SnapshotUnavailable, 503, 'DATABASE_UNAVAILABLE'),
    (NotFound, 404, 'NOT_FOUND'),
    (IdempotencyConflict, 409, None),
    (OperatorRefused, 409, None),  # The refusal code itself.
    (UnsupportedService, 409, None),
    (RideError, 400, None),
)


def create_app(
    staff: StaffApi | None = None, *, passenger: PassengerApi | None = None
) -> FastAPI:
    """Build one listener with only its selected API and a health check."""
    app = FastAPI(title='AMoDE Main Control', version='0.1.0')

    @app.get('/api/health')
    def health() -> dict[str, str]:
        return {'status': 'UP'}

    if staff is not None:
        app.include_router(staff_router(staff))
        app.include_router(admin_router(staff))
        app.include_router(signin_router(staff.auth))
        if isinstance(staff.auth.accounts, MemoryAccounts):
            app.include_router(review_router(staff.auth))
        app.add_exception_handler(
            RequestValidationError, _handler(422, 'INVALID_REQUEST')
        )
    if passenger is not None:
        app.include_router(passenger_router(passenger))
    for kind, status, code in _ERRORS:
        app.add_exception_handler(kind, _handler(status, code))
    return app


def _handler(status: int, code: str | None):
    async def handle(request: Request, error: Exception) -> JSONResponse:
        detail = code or getattr(error, 'code', 'ERROR')
        return JSONResponse({'detail': detail}, status_code=status)

    return handle
