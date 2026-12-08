"""Mock vehicles: answer IF-04 commands with IF-05 reports, without motion.

Commands are queued by `send()` and answered by `pump()`, so a test decides
when the vehicle reacts. `arrive()` finishes the current drive. Every report
carries the vehicle's epoch and a growing seq, like the real vehicle must.
"""

from __future__ import annotations

import itertools
from collections import deque
from dataclasses import dataclass, field

from amo_main_control.application.link_service import VehicleLinkService
from amo_main_control.application.messages import (
    CommandResultReport,
    VehicleCommand,
    VehicleEventReport,
    VehicleStatusReport,
)
from amo_main_control.application.report_service import VehicleReportService
from amo_main_control.domain.enums import (
    CommandResult,
    CommandType,
    StopReason,
    TargetKind,
    VehicleEventType,
    VehicleState,
)

_DRIVE_STATE = {
    TargetKind.PICKUP: VehicleState.TO_PICKUP,
    TargetKind.DEST: VehicleState.TO_DEST,
    TargetKind.DEPOT: VehicleState.TO_DEPOT,
    TargetKind.CARGO_DEPOT: VehicleState.TO_CARGO_DEPOT,
}


@dataclass
class MockCar:
    vehicle_id: int
    vehicle_no: str
    epoch: str
    x_m: float
    y_m: float
    state: VehicleState = VehicleState.CHARGING
    battery_v: float = 7.5
    seq: itertools.count = field(default_factory=lambda: itertools.count(1))
    drive: VehicleCommand | None = None  # MOVE_TO in progress


class MockVehicleLink:
    def __init__(self, places: dict[str, tuple[float, float]]) -> None:
        self.places = places
        self.reports: VehicleReportService | None = None
        self.links: VehicleLinkService | None = None
        self.cars: dict[int, MockCar] = {}
        self.inbox: deque[VehicleCommand] = deque()
        self.sent: list[VehicleCommand] = []
        self._keys = itertools.count(1)

    def attach(self, reports: VehicleReportService, links: VehicleLinkService) -> None:
        self.reports, self.links = reports, links

    def connect(self, vehicle_no: str, at_place: str) -> MockCar:
        assert self.links is not None, 'attach() first'
        vehicle_id, epoch = self.links.register(vehicle_no)
        x, y = self.places[at_place]
        car = MockCar(vehicle_id, vehicle_no, epoch, x, y)
        self.cars[vehicle_id] = car
        return car

    # VehicleCommandPort
    def send(self, command: VehicleCommand) -> None:
        self.sent.append(command)
        self.inbox.append(command)

    def pump(self) -> int:
        """Answer queued commands; return how many were handled."""
        handled = 0
        while self.inbox:
            command = self.inbox.popleft()
            car = self.cars.get(command.vehicle_id)
            if car is None or command.epoch != car.epoch:
                continue  # Old epoch: never run a command from before a reconnect.
            self._handle(car, command)
            handled += 1
        return handled

    def _handle(self, car: MockCar, command: VehicleCommand) -> None:
        self._result(car, command, CommandResult.ACCEPTED)
        if command.type is CommandType.MOVE_TO:
            self._change_state(
                car, command, _DRIVE_STATE[TargetKind(command.target_kind)]
            )
            car.drive = command
            self._event(car, command, VehicleEventType.DEPARTED)
        elif command.type is CommandType.ENTER_WAIT:
            self._change_state(car, command, VehicleState(command.wait_mode))
            self._result(car, command, CommandResult.COMPLETED)
        elif command.type is CommandType.STOP:
            self._event(car, command, VehicleEventType.STOPPED, StopReason.OPERATOR)
            self._result(car, command, CommandResult.COMPLETED)
        elif command.type is CommandType.RESUME:
            self._event(car, command, VehicleEventType.RESUMED)
            self._result(car, command, CommandResult.COMPLETED)
        else:
            self._result(car, command, CommandResult.REJECTED)

    def arrive(self, vehicle_id: int) -> None:
        """Finish the current drive: move to the target, report ARRIVED."""
        car = self.cars[vehicle_id]
        command = car.drive
        if command is None:
            return
        car.x_m, car.y_m = self.places[command.target_place_key]
        car.drive = None
        self._event(car, command, VehicleEventType.ARRIVED)
        self._result(car, command, CommandResult.COMPLETED)

    def finish_charging(self, vehicle_id: int) -> None:
        """CHARGING -> IDLE (#2). In the real system this needs battery >= 70 %."""
        car = self.cars[vehicle_id]
        self._change_state(car, None, VehicleState.IDLE)

    def publish_status(self) -> None:
        assert self.reports is not None
        for car in self.cars.values():
            self.reports.on_status(
                VehicleStatusReport(
                    vehicle_id=car.vehicle_id,
                    epoch=car.epoch,
                    seq=next(car.seq),
                    state=car.state,
                    x_m=car.x_m,
                    y_m=car.y_m,
                    yaw_rad=0.0,
                    speed_mps=0.0 if car.drive is None else 0.1,
                    battery_v=car.battery_v,
                )
            )

    def _result(self, car: MockCar, command: VehicleCommand, result: CommandResult):
        assert self.reports is not None
        self.reports.on_command_result(
            CommandResultReport(
                command.command_id, car.vehicle_id, car.epoch, next(car.seq), result
            )
        )

    def _change_state(
        self, car: MockCar, command: VehicleCommand | None, target: VehicleState
    ) -> None:
        if car.state is target:
            return
        source, car.state = car.state, target
        self._event(car, command, VehicleEventType.STATE_CHANGED, source=source)

    def _event(
        self,
        car: MockCar,
        command: VehicleCommand | None,
        kind: VehicleEventType,
        stop_reason: StopReason = StopReason.NONE,
        source: VehicleState | None = None,
    ) -> None:
        assert self.reports is not None
        self.reports.on_event(
            VehicleEventReport(
                event_key=f'{car.vehicle_no}-{next(self._keys)}',
                vehicle_id=car.vehicle_id,
                dispatch_id=command.dispatch_id if command else 0,
                command_id=command.command_id if command else 0,
                epoch=car.epoch,
                seq=next(car.seq),
                type=kind,
                state_from=source,
                state_to=car.state if kind is VehicleEventType.STATE_CHANGED else None,
                stop_reason=stop_reason,
            )
        )
