"""Dispatch: give waiting ride requests a vehicle, then send MOVE_TO PICKUP.

Runs on events, not on a timer: a new request, a vehicle becoming IDLE, a
finished dispatch, an approved restart (FMS 동작 명세, 배차 규칙 5).
"""

from __future__ import annotations

from amo_main_control.application.context import FmsContext
from amo_main_control.application.records import Dispatch, RideRequest, Vehicle
from amo_main_control.domain import dispatch_policy as policy
from amo_main_control.domain.enums import (
    CommandType,
    RequestStatus,
    StopReason,
    TargetKind,
)

WAITING = (RequestStatus.RECEIVED, RequestStatus.WAITING_DISPATCH)


class DispatchService:
    def __init__(self, ctx: FmsContext) -> None:
        self.ctx = ctx

    def try_dispatch(self) -> list[int]:
        """Assign as many waiting requests as possible; return new dispatch ids."""
        ctx = self.ctx
        assigned: list[int] = []
        with ctx.store.transaction() as store:
            waiting = [r for r in store.requests.values() if r.status in WAITING]
            queue = [policy.QueuedRequest(r.id, r.received_at) for r in waiting]
            for request_id in policy.service_order(queue):
                dispatch = self._assign(store.requests[request_id])
                if dispatch is not None:
                    assigned.append(dispatch.id)
        ctx.flush()
        return assigned

    def _candidate(self, vehicle: Vehicle, pickup: str) -> policy.Candidate:
        store = self.ctx.store
        return policy.Candidate(
            vehicle_id=vehicle.id,
            state=vehicle.state,
            dispatch_enabled=vehicle.dispatch_enabled,
            connected=vehicle.connected,
            paused=vehicle.awaiting_restart
            or vehicle.stop_reason is not StopReason.NONE,
            has_open_dispatch=store.open_dispatch_of_vehicle(vehicle.id) is not None,
            battery_percent=vehicle.battery.percent,
            pickup_eta_s=self.ctx.routes.from_pose(vehicle.x_m, vehicle.y_m, pickup),
        )

    def _assign(self, request: RideRequest) -> Dispatch | None:
        ctx, store = self.ctx, self.ctx.store
        routes = ctx.routes
        trip_s = routes.between(request.pickup, request.destination) or 0.0
        return_s = routes.between(request.destination, ctx.settings.depot_place_key)
        candidates = [
            self._candidate(v, request.pickup) for v in store.vehicles.values()
        ]
        decision = policy.pick(candidates, trip_s, return_s or 0.0, ctx.settings.energy)
        details = {'rejected': {str(k): v for k, v in decision.rejected.items()}}
        if decision.vehicle_id is None:
            if request.status is RequestStatus.RECEIVED:
                request.status = RequestStatus.WAITING_DISPATCH
            request.wait_reason = decision.wait_reason
            return None
        vehicle = store.vehicles[decision.vehicle_id]
        dispatch = Dispatch(
            id=store.next_id(),
            request_id=request.id,
            vehicle_id=vehicle.id,
            assigned_at=ctx.now(),
            pickup_eta_s=decision.pickup_eta_s,
        )
        store.dispatches[dispatch.id] = dispatch
        request.status, request.wait_reason = RequestStatus.ASSIGNED, None
        details['pickup_eta_s'] = decision.pickup_eta_s
        ctx.event(
            'DISPATCH_ASSIGNED',
            f'dispatch-{dispatch.id}',
            vehicle_id=vehicle.id,
            request_id=request.id,
            dispatch_id=dispatch.id,
            details=details,
        )
        ctx.issue(
            vehicle,
            dispatch.id,
            CommandType.MOVE_TO,
            target_kind=TargetKind.PICKUP,
            target_place_key=request.pickup,
        )
        return dispatch
