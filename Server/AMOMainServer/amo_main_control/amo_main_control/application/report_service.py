"""Vehicle registration and IF-05 reports: check, record, then react.

Principle 1: a command result only changes the command record; the vehicle
state changes only on an applied STATE_CHANGED event.
"""

from __future__ import annotations

from amo_main_control.application.context import FmsContext
from amo_main_control.application.dispatch_service import DispatchService
from amo_main_control.application.messages import (
    CommandResultReport,
    VehicleEventReport,
    VehicleStatusReport,
)
from amo_main_control.application.records import Event, Vehicle
from amo_main_control.domain import report_check as rc
from amo_main_control.domain.dispatch_policy import DISPATCHABLE_STATES
from amo_main_control.domain.enums import (
    CommandResult,
    CommandStatus,
    CommandType,
    ResultCode,
    StopReason,
    VehicleEventType,
    VehicleState,
)

_SETTLED = {
    CommandResult.ACCEPTED: CommandStatus.ACCEPTED,
    CommandResult.REJECTED: CommandStatus.REJECTED,
    CommandResult.COMPLETED: CommandStatus.COMPLETED,
    CommandResult.FAILED: CommandStatus.FAILED,
}
# Link failures: the report's seq is not consumed.
_LINK_FAILURES = {
    ResultCode.DUPLICATE,
    ResultCode.UNKNOWN_VEHICLE,
    ResultCode.STALE_EPOCH,
    ResultCode.OUT_OF_ORDER,
}
_WAIT_AFTER_ARRIVAL = {
    VehicleState.TO_PICKUP: VehicleState.WAIT_BOARDING,
    VehicleState.TO_DEST: VehicleState.STOPPED_WAIT,
}


class VehicleReportService:
    def __init__(self, ctx: FmsContext, dispatch: DispatchService) -> None:
        self.ctx = ctx
        self.dispatch = dispatch

    def _view(self, vehicle: Vehicle | None) -> rc.VehicleView | None:
        if vehicle is None or not vehicle.epoch:
            return None
        store = self.ctx.store
        dispatch = store.open_dispatch_of_vehicle(vehicle.id)
        return rc.VehicleView(
            epoch=vehicle.epoch,
            last_seq=vehicle.last_seq,
            state=vehicle.state,
            open_dispatch_id=dispatch.id if dispatch else 0,
            open_command_ids=store.open_command_ids(vehicle.id, vehicle.epoch),
        )

    def _record(self, vehicle: Vehicle | None, report, key: str, kind: str, code):
        if vehicle is not None and code not in _LINK_FAILURES:
            vehicle.last_seq = report.seq
            vehicle.last_report_at = self.ctx.now()
        self.ctx.store.add_event(
            Event(
                producer='VEHICLE',
                event_key=key,
                type=kind,
                received_at=self.ctx.now(),
                vehicle_id=report.vehicle_id,
                command_id=getattr(report, 'command_id', 0) or None,
                dispatch_id=getattr(report, 'dispatch_id', 0) or None,
                result_code=code,
            )
        )

    def on_command_result(self, report: CommandResultReport) -> ResultCode:
        with self.ctx.store.transaction() as store:
            vehicle = store.vehicles.get(report.vehicle_id)
            domain = rc.Report(
                'VEHICLE', '', report.vehicle_id, report.epoch, report.seq
            )
            code = rc.check_link(domain, self._view(vehicle)) or ResultCode.APPLIED
            command = store.commands.get(report.command_id)
            if code is ResultCode.APPLIED and (
                command is None or command.vehicle_id != report.vehicle_id
            ):
                code = ResultCode.UNKNOWN_COMMAND
            key = f'result-{report.epoch}-{report.seq}'
            self._record(vehicle, report, key, 'COMMAND_RESULT', code)
            if code is ResultCode.APPLIED and command is not None:
                command.status = _SETTLED[report.result]
                if report.result is not CommandResult.ACCEPTED:
                    command.settled_at = self.ctx.now()
            return code

    def on_event(self, report: VehicleEventReport) -> ResultCode:
        ctx = self.ctx
        redispatch = False
        with ctx.store.transaction() as store:
            vehicle = store.vehicles.get(report.vehicle_id)
            domain = rc.Report(
                producer='VEHICLE',
                event_key=report.event_key,
                vehicle_id=report.vehicle_id,
                epoch=report.epoch,
                seq=report.seq,
                dispatch_id=report.dispatch_id,
                command_id=report.command_id,
                event_type=report.type,
                state_from=report.state_from,
                state_to=report.state_to,
            )
            code = rc.check_report(domain, self._view(vehicle), store.event_keys)
            if code is ResultCode.DUPLICATE:
                return code
            self._record(vehicle, report, report.event_key, report.type, code)
            if code is ResultCode.APPLIED and vehicle is not None:
                redispatch = self._apply(vehicle, report)
        ctx.flush()
        if redispatch:
            self.dispatch.try_dispatch()
        return code

    def _apply(self, vehicle: Vehicle, report: VehicleEventReport) -> bool:
        """React to an applied event; return True if dispatch should run again."""
        kind = report.type
        if kind is VehicleEventType.STATE_CHANGED and report.state_to is not None:
            vehicle.state = report.state_to
            # IDLE, or TO_DEPOT (#13 reassign while returning), can take a ride.
            return vehicle.state in DISPATCHABLE_STATES
        if kind is VehicleEventType.ARRIVED and vehicle.state in _WAIT_AFTER_ARRIVAL:
            self.ctx.issue(
                vehicle,
                report.dispatch_id,
                CommandType.ENTER_WAIT,
                wait_mode=_WAIT_AFTER_ARRIVAL[vehicle.state],
            )
        elif kind in (VehicleEventType.STOPPED, VehicleEventType.EMERGENCY_STOP):
            vehicle.stop_reason = report.stop_reason
        elif kind is VehicleEventType.RESUMED:
            vehicle.stop_reason = StopReason.NONE
        return False

    def on_status(self, report: VehicleStatusReport) -> ResultCode:
        with self.ctx.store.transaction() as store:
            vehicle = store.vehicles.get(report.vehicle_id)
            domain = rc.Report(
                'VEHICLE', '', report.vehicle_id, report.epoch, report.seq
            )
            code = rc.check_status(domain, self._view(vehicle))
            if code is not ResultCode.APPLIED or vehicle is None:
                return code  # Periodic samples are not kept as events.
            vehicle.last_seq, vehicle.last_report_at = report.seq, self.ctx.now()
            vehicle.connected = True
            vehicle.x_m, vehicle.y_m, vehicle.yaw_rad = (
                report.x_m,
                report.y_m,
                report.yaw_rad,
            )
            vehicle.speed_mps = report.speed_mps
            vehicle.battery.update(report.battery_v)
            return code
