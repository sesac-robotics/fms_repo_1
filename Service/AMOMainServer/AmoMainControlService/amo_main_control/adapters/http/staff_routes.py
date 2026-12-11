"""Routes for staff (the PyQt FMS): sign-in, snapshot and operator commands.

Every route but login needs `Authorization: Bearer <token>` from login.
Commands answer 202: the vehicle has been sent the command, which is not the
same as the vehicle having done it. The snapshot shows what it did.
"""

# No `from __future__ import annotations`: FastAPI must resolve the local
# `Staff` alias inside staff_router() when the routes are defined.

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from amo_main_control.application.auth import AuthService, Principal, SignIn
from amo_main_control.application.operator_service import OperatorService
from amo_main_control.application.ports import OperationsReader


@dataclass(frozen=True, slots=True)
class StaffApi:
    auth: AuthService
    operations: OperationsReader | None = None  # None: no snapshot source yet.
    operator: OperatorService | None = None  # None: no vehicle link yet.
    signals: dict[str, Callable[[str, int], int]] | None = None


class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class SignalBody(BaseModel):
    command: str = Field(min_length=1, max_length=47)


class DispatchBody(BaseModel):
    enabled: bool


def session_body(signed: SignIn) -> dict[str, Any]:
    """Return the public IF-03 sign-in shape for every verified login method."""
    return {
        'token': signed.token,
        'expiresAt': signed.expires_at.isoformat().replace('+00:00', 'Z'),
        'account': {
            'id': signed.account.id,
            'name': signed.account.name,
            'role': signed.account.role,
        },
    }


def staff_router(staff: StaffApi) -> APIRouter:
    router = APIRouter(prefix='/api')

    def principal(authorization: Annotated[str, Header()] = '') -> Principal:
        return staff.auth.verify(authorization)

    Staff = Annotated[Principal, Depends(principal)]

    def operator() -> OperatorService:
        if staff.operator is None:
            raise HTTPException(503, 'VEHICLE_LINK_NOT_READY')
        return staff.operator

    @router.post('/auth/login')
    @router.post('/auth/desktop/login')
    def login(body: LoginBody) -> dict[str, Any]:
        signed = staff.auth.login(body.email, body.password)
        return session_body(signed)

    @router.post('/auth/logout', status_code=204)
    def logout(who: Staff) -> None:
        staff.auth.logout(who)

    @router.post('/signals/{board}/commands', status_code=202)
    def signal(board: str, body: SignalBody, who: Staff) -> dict[str, int]:
        if not staff.signals or board not in staff.signals:
            raise HTTPException(503, 'SIGNAL_UNAVAILABLE')
        try:
            return {'commandId': staff.signals[board](body.command, who.account_id)}
        except ValueError as error:
            raise HTTPException(422, 'INVALID_COMMAND') from error
        except ConnectionError as error:
            raise HTTPException(409, 'SIGNAL_BUSY_OR_OFFLINE') from error

    @router.get('/operations')
    def operations(who: Staff) -> dict[str, Any]:
        if staff.operations is None:
            raise HTTPException(503, 'OPERATIONS_NOT_CONFIGURED')
        return staff.operations()

    @router.post('/vehicles/{vehicle_id}/stop', status_code=202)
    def stop(vehicle_id: int, who: Staff) -> dict[str, int]:
        return {'commandId': operator().stop(vehicle_id, who.account_id)}

    @router.post('/vehicles/{vehicle_id}/resume', status_code=202)
    def resume(vehicle_id: int, who: Staff) -> dict[str, int]:
        return {'commandId': operator().resume(vehicle_id, who.account_id)}

    @router.post('/vehicles/{vehicle_id}/restart-approval', status_code=202)
    def approve(vehicle_id: int, who: Staff) -> dict[str, bool]:
        operator().approve_restart(vehicle_id, who.account_id)
        return {'approved': True}

    @router.post('/vehicles/{vehicle_id}/recall', status_code=202)
    def recall(vehicle_id: int, who: Staff) -> dict[str, bool]:
        operator().recall(vehicle_id, who.account_id)
        return {'recalled': True}

    @router.put('/vehicles/{vehicle_id}/dispatch-enabled')
    def set_dispatch(
        vehicle_id: int, body: DispatchBody, who: Staff
    ) -> dict[str, bool]:
        operator().set_dispatch(vehicle_id, body.enabled, who.account_id)
        return {'dispatchEnabled': body.enabled}

    return router
