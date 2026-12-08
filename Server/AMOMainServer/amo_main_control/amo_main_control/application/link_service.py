"""Vehicle connections: registration (epoch), restart approval, link timeout.

Principle 5 (FMS 동작 명세): after a reconnect the old epoch's open commands are
EXPIRED, and no new command goes out until an operator approves the restart.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from amo_main_control.application.context import FmsContext
from amo_main_control.application.dispatch_service import DispatchService
from amo_main_control.domain.enums import CommandStatus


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
                if command.vehicle_id == vehicle.id and command.status in (
                    CommandStatus.ISSUED,
                    CommandStatus.ACCEPTED,
                ):
                    command.status, command.settled_at = (
                        CommandStatus.EXPIRED,
                        ctx.now(),
                    )
            vehicle.epoch, vehicle.last_seq = uuid.uuid4().hex[:12], 0
            vehicle.connected, vehicle.last_report_at = True, ctx.now()
            vehicle.awaiting_restart = reconnect
            ctx.event(
                'CONNECTED',
                f'connect-{vehicle.id}-{vehicle.epoch}',
                vehicle_id=vehicle.id,
                details={'reconnect': reconnect},
            )
            return vehicle.id, vehicle.epoch

    def approve_restart(self, vehicle_id: int) -> None:
        with self.ctx.store.transaction() as store:
            store.vehicles[vehicle_id].awaiting_restart = False
        self.dispatch.try_dispatch()

    def check_links(self) -> list[int]:
        """Mark vehicles silent for longer than the timeout as LINK_LOST."""
        ctx = self.ctx
        limit = ctx.now() - timedelta(seconds=ctx.settings.link_timeout_s)
        lost: list[int] = []
        with ctx.store.transaction() as store:
            for v in store.vehicles.values():
                if (
                    v.connected
                    and v.last_report_at is not None
                    and v.last_report_at < limit
                ):
                    v.connected = False
                    lost.append(v.id)
                    ctx.event(
                        'LINK_LOST',
                        f'lost-{v.id}-{v.epoch}-{v.last_seq}',
                        vehicle_id=v.id,
                    )
        return lost
