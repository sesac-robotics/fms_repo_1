"""Routes for staff (the PyQt FMS): sign-in, snapshot and operator commands.

Every route but login needs `Authorization: Bearer <token>` from login.
Commands answer 202: the vehicle has been sent the command, which is not the
same as the vehicle having done it. The snapshot shows what it did.
"""

# No `from __future__ import annotations`: FastAPI must resolve the local
# `Staff` alias inside staff_router() when the routes are defined.

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from amo_main_control.application.auth import AuthService, Principal
from amo_main_control.application.operator_service import OperatorService
from amo_main_control.application.ports import OperationsReader


@dataclass(frozen=True, slots=True)
class StaffApi:
    auth: AuthService
    operations: OperationsReader | None = None  # None: no snapshot source yet.
    operator: OperatorService | None = None  # None: no vehicle link yet.


class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class DispatchBody(BaseModel):
    enabled: bool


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
    def login(body: LoginBody) -> dict[str, Any]:
        signed = staff.auth.login(body.email, body.password)
        return {
            'token': signed.token,
            'expiresAt': signed.expires_at.isoformat().replace('+00:00', 'Z'),
            'account': {
                'id': signed.account.id,
                'name': signed.account.name,
                'role': signed.account.role,
            },
        }

    @router.post('/auth/logout', status_code=204)
    def logout(who: Staff) -> None:
        staff.auth.logout(who)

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
