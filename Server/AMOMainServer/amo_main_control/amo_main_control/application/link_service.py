"""Vehicle connections: registration (epoch), restart approval, link timeout.

Principle 5 (FMS 동작 명세): after a reconnect the old epoch's open commands are
EXPIRED, and no new command goes out until an operator approves the restart.
A lost link gives an unboarded ride back to the queue for another vehicle.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from amo_main_control.application import motion
from amo_main_control.application.context import FmsContext
from amo_main_control.application.dispatch_service import DispatchService
from amo_main_control.domain.enums import CommandStatus, CommandType

_OPEN = (CommandStatus.ISSUED, CommandStatus.ACCEPTED)


class UnknownVehicle(Exception):
    pass


class VehicleLinkService:
    def __init__(self, ctx: FmsContext, dispatch: DispatchService) -> None:
        self.ctx = ctx
        self.dispatch = dispatch

    def register(self, vehicle_no: str) -> tuple[int, str]:
        """`/amo/register`: issue a new epoch; expire commands of the old one."""
        ctx = self.ctx
        with ctx.store.transaction() as store:
            vehicle = store.vehicle_by_no(vehicle_no)
            if vehicle is None:
                raise UnknownVehicle(vehicle_no)
            reconnect = bool(vehicle.epoch)
            for command in store.commands.values():
                if command.vehicle_id == vehicle.id and command.status in _OPEN:
                    command.status = CommandStatus.EXPIRED
                    command.settled_at = ctx.now()
            vehicle.epoch, vehicle.last_seq = uuid.uuid4().hex[:12], {}
            vehicle.connected, vehicle.last_report_at = True, ctx.now()
            vehicle.awaiting_restart = vehicle.awaiting_restart or reconnect
            ctx.event(
                'CONNECTED',
                f'connect-{vehicle.id}-{vehicle.epoch}',
                vehicle_id=vehicle.id,
                details={'reconnect': reconnect},
            )
            result = vehicle.id, vehicle.epoch
        self.dispatch.try_dispatch()  # A new vehicle may serve a waiting ride.
        return result

    def approve_restart(self, vehicle_id: int) -> None:
        """Operator approval after a reconnect or an emergency stop."""
        ctx = self.ctx
        with ctx.store.transaction() as store:
            vehicle = store.vehicles[vehicle_id]
            vehicle.awaiting_restart = False
            ctx.event(
                'RESTART_APPROVED',
                f'restart-{vehicle_id}-{vehicle.epoch}-{ctx.now().isoformat()}',
                vehicle_id=vehicle_id,
            )
            if vehicle.stopped:
                ctx.issue(vehicle, 0, CommandType.RESUME)  # Moves on RESUMED.
            else:
                motion.resume(ctx, vehicle)
        ctx.flush()
        self.dispatch.try_dispatch()

    def check_links(self) -> list[int]:
        """Mark vehicles silent for longer than the timeout as LINK_LOST."""
        ctx = self.ctx
        limit = ctx.now() - timedelta(seconds=ctx.settings.link_timeout_s)
        lost: list[int] = []
        with ctx.store.transaction() as store:
            for v in store.vehicles.values():
                if not v.connected or v.last_report_at is None:
                    continue
                if v.last_report_at >= limit:
                    continue
                v.connected = False
                lost.append(v.id)
                ctx.event(
                    'LINK_LOST',
                    f'lost-{v.id}-{v.epoch}-{v.last_report_at.isoformat()}',
                    vehicle_id=v.id,
                )
                dispatch = store.open_dispatch_of_vehicle(v.id)
                if dispatch is not None:
                    self.dispatch.release(dispatch, 'LINK_LOST')
        ctx.flush()
        if lost:
            self.dispatch.try_dispatch()
        return lost
