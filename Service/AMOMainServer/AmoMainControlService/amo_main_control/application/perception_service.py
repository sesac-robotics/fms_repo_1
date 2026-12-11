"""IF-09 passenger checks: boarding starts the ride, alighting ends it.

The vision side (or the "출발" button fallback) has already matched the person
to the caller; this service checks the ride and vehicle are in the right state.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from amo_main_control.application import motion
from amo_main_control.application.context import FmsContext
from amo_main_control.application.dispatch_service import DispatchService
from amo_main_control.application.ride_service import RideError
from amo_main_control.domain import request_state
from amo_main_control.domain.enums import (
    CheckKind,
    CheckResult,
    DispatchStatus,
    EndReason,
    RequestStatus,
    ServiceType,
    VehicleState,
)


class CheckRejected(RideError):
    code = 'CHECK_REJECTED'  # 409


@dataclass(frozen=True)
class Observation:
    """One trusted passenger judgement. Both source times are aware UTC instants."""

    key: str
    observed: datetime
    checked: datetime
    user_id: int


_EXPECTED = {
    CheckKind.BOARDING: (RequestStatus.ASSIGNED, VehicleState.WAIT_BOARDING),
    CheckKind.ALIGHTING: (RequestStatus.IN_PROGRESS, VehicleState.STOPPED_WAIT),
}


class PerceptionService:
    def __init__(self, ctx: FmsContext, dispatch: DispatchService) -> None:
        self.ctx = ctx
        self.dispatch = dispatch

    def on_passenger_check(
        self,
        request_id: int,
        vehicle_id: int,
        kind: CheckKind,
        result: CheckResult,
        result_key: str,
        *,
        observation: Observation | None = None,
    ) -> None:
        """result_key: the sender's id for this judgement (IF-09 `resultKey`).

        Every judgement is kept (a MISMATCH and a later CONFIRMED are two
        records); the same result_key again changes nothing.
        """
        ctx = self.ctx
        key = f'check-{request_id}-{result_key}'
        with ctx.store.transaction() as store:
            if observation:
                evidence = dict(
                    trip=request_id,
                    vehicle=vehicle_id,
                    check=str(kind),
                    result=str(result),
                    resultKey=result_key,
                    observed=observation.observed.isoformat(),
                    checked=observation.checked.isoformat(),
                    user=observation.user_id,
                )
                marker = 'vision-' + observation.key
                previous = store.event_details(marker)
                if previous is not None:
                    if previous != evidence:
                        raise CheckRejected('Observation key reused')
                    return
                if ('MAIN_CONTROL', key) in store.event_keys:
                    raise CheckRejected('Result already bound to another observation')
            if ('MAIN_CONTROL', key) in store.event_keys:
                return
            request = store.requests.get(request_id)
            dispatch = store.open_dispatch_of_request(request_id)
            if request is None or dispatch is None or dispatch.vehicle_id != vehicle_id:
                raise CheckRejected('not the current dispatch of this ride')
            vehicle = store.vehicles[vehicle_id]
            if not request.managed or request.service_type is ServiceType.CARGO:
                raise CheckRejected('Passenger checks cannot confirm cargo')
            if request.service_type is ServiceType.RENT and kind == CheckKind.ALIGHTING:
                if (
                    request.status != RequestStatus.IN_PROGRESS
                    or not (
                        ctx.settings.simulated_services
                        or request.rental_return_requested
                        or request.remaining_at(ctx.now()) == 0
                    )
                    or not (
                        vehicle.state
                        in (VehicleState.RETURN_WAIT, VehicleState.STOPPED_WAIT)
                        or (
                            vehicle.state == VehicleState.WAIT_BOARDING
                            and request.destination is None
                        )
                    )
                    or not motion.is_ready(vehicle)
                ):
                    raise CheckRejected(
                        'Return requires a stationary rental and confirmation'
                    )
            elif (request.status, vehicle.state) != _EXPECTED[kind]:
                raise CheckRejected(f'{kind} while {request.status}/{vehicle.state}')
            if observation:
                now = ctx.now()
                if (
                    request.user_id != observation.user_id
                    or not vehicle.connected
                    or vehicle.awaiting_restart
                    or vehicle.state_since is None
                    or observation.observed < vehicle.state_since
                    or not dispatch.assigned_at
                    <= observation.observed
                    <= observation.checked
                    <= now
                    or now - observation.observed > timedelta(seconds=5)
                ):
                    raise CheckRejected('Stale or unrelated passenger check')
                ctx.event(
                    'VISION_OBSERVED',
                    marker,
                    vehicle_id=vehicle_id,
                    dispatch_id=dispatch.id,
                    request_id=request_id,
                    details=evidence,
                )
            ctx.event(
                f'PASSENGER_{kind}',
                key,
                vehicle_id=vehicle_id,
                request_id=request_id,
                dispatch_id=dispatch.id,
                details={
                    'result': str(result),
                    'resultKey': result_key,
                    'checkedAt': observation.checked.isoformat()
                    if observation
                    else None,
                },
            )
            if result is not CheckResult.CONFIRMED:
                return
            if request.service_type is ServiceType.RENT:
                if kind is CheckKind.BOARDING:
                    request.rental_remaining_s = request.rental_duration_s
                    if ctx.settings.simulated_services:
                        stops = {'S1': 'S2', 'S2': 'S3', 'S3': 'S4', 'S4': 'S1'}
                        request.destination = stops[request.pickup]
                    else:
                        request.rental_deadline = ctx.now() + timedelta(
                            seconds=request.rental_duration_s
                        )
                else:
                    request.rental_remaining_s = request.remaining_at(ctx.now())
                    request.rental_deadline = None
                ctx.event(
                    'RENTAL_STARTED'
                    if kind is CheckKind.BOARDING
                    else 'RENTAL_RETURNED',
                    f'rental-{dispatch.id}-{kind}',
                    request_id=request_id,
                    vehicle_id=vehicle_id,
                    dispatch_id=dispatch.id,
                    details={'remainingS': request.rental_remaining_s},
                )
            if kind is CheckKind.BOARDING:
                request.status = request_state.advance(
                    request.status, RequestStatus.IN_PROGRESS
                )
            else:
                request.status = request_state.advance(
                    request.status, RequestStatus.COMPLETED
                )
                dispatch.status = DispatchStatus.COMPLETED
                dispatch.ended_at = ctx.now()
                dispatch.end_reason = EndReason.TRIP_COMPLETED
            # Departs only if the vehicle may move; otherwise on RESUMED or
            # restart approval (motion.resume).
            motion.resume(ctx, vehicle)
        ctx.flush()
