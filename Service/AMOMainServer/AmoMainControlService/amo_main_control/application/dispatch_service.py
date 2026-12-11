"""Dispatch: give waiting ride requests a vehicle, and take it back when it fails.

Runs on events, not on a timer: a new request, a vehicle becoming IDLE or
TO_DEPOT, a released dispatch, a restored link or approved restart
(FMS 동작 명세, 배차 규칙 5). The vehicle is sent through `motion.resume()`.
"""

from __future__ import annotations

from amo_main_control.application import motion
from amo_main_control.application.context import FmsContext
from amo_main_control.application.records import (
    Command,
    Dispatch,
    RideRequest,
    Vehicle,
)
from amo_main_control.domain import dispatch_policy as policy
from amo_main_control.domain import request_state
from amo_main_control.domain.cargo import LOAD, UNLOAD
from amo_main_control.domain.enums import (
    CommandType,
    DispatchStatus,
    EndReason,
    RequestStatus,
    VehicleState,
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
            waiting = [
                r for r in store.requests.values() if r.managed and r.status in WAITING
            ]
            queue = [policy.QueuedRequest(r.id, r.received_at) for r in waiting]
            for request_id in policy.service_order(queue):
                dispatch = self._assign(store.requests[request_id])
                if dispatch is not None:
                    assigned.append(dispatch.id)
        ctx.flush()
        return assigned

    def release(self, dispatch: Dispatch, cause: str) -> bool:
        """Give a ride back to the queue if nobody has boarded yet.

        Call inside a transaction. With a passenger on board the dispatch
        stays: the vehicle continues after the operator's approval. A vehicle
        that may still be heading to the released pickup is sent home, now or
        as soon as it may move (`needs_home`).
        """
        ctx, store = self.ctx, self.ctx.store
        request = store.requests[dispatch.request_id]
        if dispatch.status is not DispatchStatus.ASSIGNED:
            return False
        if (
            not request.managed
            or request.cargo_step is not None
            or request.status is not RequestStatus.ASSIGNED
        ):
            return False
        vehicle = store.vehicles[dispatch.vehicle_id]
        heading_there = motion.has_open_drive(ctx, vehicle, dispatch.id)
        dispatch.status, dispatch.ended_at = DispatchStatus.CANCELLED, ctx.now()
        dispatch.end_reason = EndReason.REASSIGNED
        request.status = request_state.advance(
            request.status, RequestStatus.WAITING_DISPATCH
        )
        ctx.event(
            'DISPATCH_ENDED',
            f'release-{dispatch.id}',
            vehicle_id=vehicle.id,
            request_id=request.id,
            dispatch_id=dispatch.id,
            details={'end_reason': EndReason.REASSIGNED, 'cause': cause},
        )
        if heading_there:
            motion.send_home(ctx, vehicle)
        else:
            motion.resume(ctx, vehicle)
        return True

    def drive_failed(self, command: Command, cause: str) -> None:
        """The vehicle will not do this command (refused, failed, unsent, lost).

        The vehicle is held for the operator (NEEDS_OPERATOR): no new drive and
        no dispatch until approved; approval resends the current drive. A ride
        nobody has boarded goes back to the queue. Older, superseded drives
        are ignored.
        """
        ctx = self.ctx
        with ctx.store.transaction() as store:
            vehicle = store.vehicles.get(command.vehicle_id)
            if vehicle is None:
                return
            if command.type is CommandType.MOVE_TO:
                latest = motion.latest_drive(ctx, vehicle)
                if latest is None or latest.id != command.id:
                    return
            vehicle.awaiting_restart = True
            ctx.event(
                'NEEDS_OPERATOR',
                f'operator-{command.id}-{cause}',
                vehicle_id=vehicle.id,
                command_id=command.id,
                dispatch_id=command.dispatch_id or None,
                details={'cause': cause, 'command': command.type, **command.params},
            )
            dispatch = store.dispatches.get(command.dispatch_id)
            if command.type is CommandType.MOVE_TO and dispatch is not None:
                self.release(dispatch, cause)
        ctx.flush()
        self.try_dispatch()

    def _candidate(self, vehicle: Vehicle, request: RideRequest) -> policy.Candidate:
        store = self.ctx.store
        routes = self.ctx.routes
        if request.cargo_step:
            to_load = routes.from_pose(vehicle.x_m, vehicle.y_m, LOAD)
            onward = routes.between(LOAD, request.pickup)
            eta = None if to_load is None or onward is None else to_load + onward
        else:
            eta = routes.from_pose(vehicle.x_m, vehicle.y_m, request.pickup)
        return policy.Candidate(
            vehicle_id=vehicle.id,
            state=vehicle.state,
            dispatch_enabled=vehicle.dispatch_enabled,
            connected=vehicle.connected,
            paused=vehicle.awaiting_restart
            or vehicle.stopped
            or store.current_use(vehicle.id) is not None
            or (
                vehicle.state is VehicleState.TO_DEPOT
                and (
                    request.cargo_step is not None
                    or not self.ctx.settings.redispatch_on_return
                )
            ),
            has_open_dispatch=store.open_dispatch_of_vehicle(vehicle.id) is not None,
            battery_percent=vehicle.battery.percent,
            pickup_eta_s=eta,
        )

    def _assign(self, request: RideRequest) -> Dispatch | None:
        ctx, store = self.ctx, self.ctx.store
        routes = ctx.routes
        end = request.destination or request.pickup
        trip_s = routes.between(request.pickup, end) or 0.0
        trip_s = max(trip_s, request.rental_duration_s or 0)
        home = ctx.settings.depot_place_key
        return_s = routes.between(end, home)
        if request.cargo_step:
            return_s = (routes.between(end, UNLOAD) or 0) + (
                routes.between(UNLOAD, home) or 0
            )
        candidates = [
            self._candidate(v, request)
            for v in store.vehicles.values()
            if ctx.link is not None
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
        request.status = request_state.advance(request.status, RequestStatus.ASSIGNED)
        request.wait_reason = None
        details['pickup_eta_s'] = decision.pickup_eta_s
        ctx.event(
            'DISPATCH_ASSIGNED',
            f'dispatch-{dispatch.id}',
            vehicle_id=vehicle.id,
            request_id=request.id,
            dispatch_id=dispatch.id,
            details=details,
        )
        motion.resume(ctx, vehicle)
        return dispatch
