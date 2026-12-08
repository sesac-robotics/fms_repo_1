"""Simulation mode: four mock Pinkies that drive, board and charge on their own.

Only for running the FMS screen without robots (AMO_SIMULATION=1). Nothing here
moves a real vehicle; results from it are simulated, never physical.
Each `step(dt)` moves the cars along straight lines at `speed_mps`, plays the
passenger (boarding / alighting confirmed after `board_s`), charges at the
depot, sends status, creates a ride every `ride_every_s` and runs `Fms.tick()`.
"""

from __future__ import annotations

import logging
import math
import random
import threading
import uuid
from dataclasses import dataclass

from amo_main_control.adapters.mock.car import MockCar
from amo_main_control.adapters.mock.mock_vehicle import MockVehicleLink
from amo_main_control.application.fms import Fms
from amo_main_control.application.ride_service import RideError
from amo_main_control.domain.enums import CheckKind, CheckResult, TargetKind
from amo_main_control.domain.enums import VehicleState as S

_log = logging.getLogger(__name__)

# v0.2 schematic coordinates of S1-S4 (demo seed); DEPOT is a placeholder.
SIM_PLACES = {
    'S1': (0.516, 0.913),
    'S2': (1.843, 0.913),
    'S3': (0.653, 0.427),
    'S4': (2.085, 0.255),
    'DEPOT': (0.2, 0.2),
}
STOPS = ('S1', 'S2', 'S3', 'S4')
SIM_VEHICLES = ('PINKY-01', 'PINKY-02', 'PINKY-03', 'PINKY-04')
_FULL_V, _EMPTY_V = 7.6, 6.8  # Pinky battery curve: 100 % and 0 %.
_READY_V = _EMPTY_V + 0.7 * (_FULL_V - _EMPTY_V)  # 70 % charging guard.


@dataclass(frozen=True, slots=True)
class SimSettings:
    speed_mps: float = 0.1
    ride_every_s: float = 30.0  # 0 turns automatic rides off.
    board_s: float = 5.0
    drain_v_per_s: float = 0.0005
    charge_v_per_s: float = 0.005
    user_id: int = 1  # Must exist in `users` when a database is used.
    seed: int = 7


class Simulator:
    def __init__(
        self, fms: Fms, link: MockVehicleLink, settings: SimSettings | None = None
    ) -> None:
        self.fms, self.link = fms, link
        self.settings = settings or SimSettings()
        self._rng = random.Random(self.settings.seed)
        self._run = uuid.uuid4().hex[:6]  # Keeps ride keys unique across runs.
        self._rides = 0
        self._next_ride = self.settings.ride_every_s
        self._clock = 0.0
        self._since: dict[int, tuple[S, float]] = {}  # Car id -> (state, since).

    def start(self, vehicle_nos: tuple[str, ...] = SIM_VEHICLES) -> None:
        for bay, vehicle_no in enumerate(vehicle_nos):
            if self.fms.store.vehicle_by_no(vehicle_no) is None:
                self.fms.add_vehicle(vehicle_no)
            car = self.link.connect(vehicle_no, 'DEPOT')
            car.x_m += 0.12 * bay  # Side by side in the charging bays.

    def step(self, dt: float) -> None:
        self._clock += dt
        self.link.pump()
        for car in list(self.link.cars.values()):
            self._drive(car, dt)
            self._wait(car, dt)
        self.link.pump()
        self.link.publish_status()
        self._maybe_ride()
        self.fms.tick()

    def run(self, stop: threading.Event, period_s: float = 1.0) -> None:
        """Step until `stop` is set; one failed step is logged, not fatal."""
        while not stop.wait(period_s):
            try:
                self.step(period_s)
            except Exception:
                _log.exception('Simulation step failed')

    def _drive(self, car: MockCar, dt: float) -> None:
        if car.drive is None or car.halted:
            return
        tx, ty = SIM_PLACES[car.drive.target_place_key]
        distance = math.dist((car.x_m, car.y_m), (tx, ty))
        travel = self.settings.speed_mps * dt
        car.battery_v = max(_EMPTY_V, car.battery_v - self.settings.drain_v_per_s * dt)
        if distance > travel:
            car.x_m += (tx - car.x_m) * travel / distance
            car.y_m += (ty - car.y_m) * travel / distance
            return
        home = car.drive.target_kind == TargetKind.DEPOT
        self.link.arrive(car.vehicle_id)
        if home:
            self.link.dock(car.vehicle_id)

    def _wait(self, car: MockCar, dt: float) -> None:
        state, since = self._since.get(car.vehicle_id, (None, self._clock))
        if state is not car.state:
            self._since[car.vehicle_id] = (car.state, self._clock)
            since = self._clock
        waited = self._clock - since
        if car.state is S.CHARGING:
            charged = car.battery_v + self.settings.charge_v_per_s * dt
            car.battery_v = min(_FULL_V, charged)
            if car.battery_v >= _READY_V and waited >= self.settings.board_s:
                self.link.finish_charging(car.vehicle_id)
        elif car.state is S.WAIT_BOARDING and waited >= self.settings.board_s:
            self._passenger(car, CheckKind.BOARDING)
        elif car.state is S.STOPPED_WAIT and waited >= self.settings.board_s:
            self._passenger(car, CheckKind.ALIGHTING)

    def _passenger(self, car: MockCar, kind: CheckKind) -> None:
        dispatch = self.fms.store.open_dispatch_of_vehicle(car.vehicle_id)
        if dispatch is None:
            return
        try:
            self.fms.perception.on_passenger_check(
                dispatch.request_id,
                car.vehicle_id,
                kind,
                CheckResult.CONFIRMED,
                f'sim-{dispatch.id}-{kind}',
            )
        except RideError as error:  # E.g. the ride was taken away meanwhile.
            _log.debug('Simulated %s refused: %s', kind, error)

    def _maybe_ride(self) -> None:
        every = self.settings.ride_every_s
        if every <= 0 or self._clock < self._next_ride:
            return
        self._next_ride += every
        self._rides += 1
        pickup, destination = self._rng.sample(STOPS, 2)
        key = f'sim-{self._run}-{self._rides}'
        try:
            self.fms.rides.request_ride(self.settings.user_id, key, pickup, destination)
        except RideError as error:
            _log.warning('Simulated ride refused: %s', error)
