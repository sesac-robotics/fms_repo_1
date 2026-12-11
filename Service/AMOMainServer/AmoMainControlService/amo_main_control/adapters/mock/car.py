"""State of one mock vehicle."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from amo_main_control.application.messages import VehicleCommand, VehicleStatusReport
from amo_main_control.domain.enums import CommandType, VehicleState


@dataclass(frozen=True, slots=True)
class SimSettings:
    """Mock timing in seconds, speed in m/s and battery rates in volts per second."""

    speed_mps: float = 0.1
    auto_passenger: bool = True
    ride_every_s: float = 30.0  # 0 turns automatic rides off.
    board_s: float = 5.0
    drain_v_per_s: float = 0.0005
    charge_v_per_s: float = 0.005
    user_id: int = 1  # Must exist in `users` when a database is used.
    seed: int = 7
    clock_rate: float = 1.0  # Simulation seconds per real second.


@dataclass
class MockCar:
    vehicle_id: int
    vehicle_no: str
    epoch: str
    x_m: float
    y_m: float
    state: VehicleState = VehicleState.CHARGING
    battery_v: float = 7.5
    yaw_rad: float = 0.0  # Heading, counter-clockwise from the map x axis.
    speed_mps: float = 0.0
    # One counter per report stream (event, command result, status).
    event_seq: itertools.count = field(default_factory=lambda: itertools.count(1))
    result_seq: itertools.count = field(default_factory=lambda: itertools.count(1))
    status_seq: itertools.count = field(default_factory=lambda: itertools.count(1))
    drive: VehicleCommand | None = None  # MOVE_TO in progress
    travel_seconds: float | None = None  # Real travel time for this drive sample.
    halted: bool = False  # Stopped (operator or emergency) until RESUME.
    refuse: set[CommandType] = field(default_factory=set)  # Answer REJECTED.

    def status(self, distances: dict[int, float] | None) -> VehicleStatusReport:
        """Bind the active command's remaining route metres to this pose sample."""
        command = self.drive
        extra = {}
        if (
            command is not None
            and not self.halted
            and distances
            and command.command_id in distances
        ):
            extra['remainingDistanceMeters'] = distances[command.command_id]
            if self.travel_seconds is not None:
                extra['arrivalEtaS'] = self.travel_seconds
        return VehicleStatusReport(
            vehicle_id=self.vehicle_id,
            epoch=self.epoch,
            seq=next(self.status_seq),
            state=self.state,
            x_m=self.x_m,
            y_m=self.y_m,
            yaw_rad=self.yaw_rad,
            speed_mps=0.0 if command is None else self.speed_mps,
            battery_v=self.battery_v,
            extra=extra,
            dispatch_id=command.dispatch_id if command and extra else None,
        )
