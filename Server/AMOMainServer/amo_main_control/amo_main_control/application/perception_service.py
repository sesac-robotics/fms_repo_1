"""IF-09 passenger checks: boarding starts the ride, alighting ends it.

The vision side (or the "출발" button fallback) has already matched the person
to the caller; this service checks the ride and vehicle are in the right state.
"""

from __future__ import annotations

from amo_main_control.application.context import FmsContext
from amo_main_control.application.dispatch_service import DispatchService
from amo_main_control.application.ride_service import RideError
from amo_main_control.domain import request_state
from amo_main_control.domain.enums import (
    CheckKind,
    CheckResult,
    CommandType,
    DispatchStatus,
    EndReason,
    RequestStatus,
    TargetKind,
    VehicleState,
)


class CheckRejected(RideError):
    code = 'CHECK_REJECTED'  # 409


_EXPECTED = {
    CheckKind.BOARDING: (RequestStatus.ASSIGNED, VehicleState.WAIT_BOARDING),
    CheckKind.ALIGHTING: (RequestStatus.IN_PROGRESS, VehicleState.STOPPED_WAIT),
}


class PerceptionService:
    def __init__(self, ctx: FmsContext, dispatch: DispatchService) -> None:
        self.ctx = ctx
        self.dispatch = dispatch

    def on_passenger_check(
        self, request_id: int, vehicle_id: int, kind: CheckKind, result: CheckResult
    ) -> None:
        ctx = self.ctx
        with ctx.store.transaction() as store:
            request = store.requests.get(request_id)
            dispatch = store.open_dispatch_of_request(request_id)
            if request is None or dispatch is None or dispatch.vehicle_id != vehicle_id:
                raise CheckRejected('not the current dispatch of this ride')
            vehicle = store.vehicles[vehicle_id]
            if (request.status, vehicle.state) != _EXPECTED[kind]:
                raise CheckRejected(f'{kind} while {request.status}/{vehicle.state}')
            ctx.event(
                f'PASSENGER_{kind}',
                f'check-{request_id}-{kind}',
                vehicle_id=vehicle_id,
                request_id=request_id,
                dispatch_id=dispatch.id,
                details={'result': str(result)},
            )
            if result is not CheckResult.CONFIRMED:
                return
            if kind is CheckKind.BOARDING:
                request.status = request_state.advance(
                    request.status, RequestStatus.IN_PROGRESS
                )
                ctx.issue(
                    vehicle,
                    dispatch.id,
                    CommandType.MOVE_TO,
                    target_kind=TargetKind.DEST,
                    target_place_key=request.destination,
                )
            else:
                request.status = request_state.advance(
                    request.status, RequestStatus.COMPLETED
                )
                dispatch.status = DispatchStatus.COMPLETED
                dispatch.ended_at = ctx.now()
                dispatch.end_reason = EndReason.TRIP_COMPLETED
                ctx.issue(
                    vehicle,
                    0,
                    CommandType.MOVE_TO,
                    target_kind=TargetKind.DEPOT,
                    target_place_key=ctx.settings.depot_place_key,
                )
        ctx.flush()
