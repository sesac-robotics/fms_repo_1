"""Simulation mode: four mock Pinkies that drive, board and charge on their own.

Only for running the FMS screen without robots (AMO_SIMULATION=1). Nothing here
moves a real vehicle; results from it are simulated, never physical.
Each `step(dt)` moves the cars along the F-17 lane graph (amode-map) at
`speed_mps` or the zone limit, holds them at a stop line while their signal is
not green, plays the passenger (boarding / alighting confirmed after
`board_s`), charges at the depot, sends status, creates a ride every
`ride_every_s` and runs `Fms.tick()`.
"""

from __future__ import annotations

import logging
import math
import random
import threading
import uuid

from amo_main_control.adapters.mock.car import MockCar, SimSettings
from amo_main_control.adapters.mock.charging import MockChargers
from amo_main_control.adapters.mock.handoffs import at_stop
from amo_main_control.adapters.mock.mock_vehicle import MockVehicleLink
from amo_main_control.adapters.mock.signals import MockSignalController
from amo_main_control.adapters.mock.trips import (
    Trip,
    load_graph,
    place_points,
    plan_trip,
    remaining_seconds,
    where,
)
from amo_main_control.application.fms import Fms
from amo_main_control.application.messages import VehicleCommand
from amo_main_control.application.rental import elapse
from amo_main_control.application.ride_service import RideError
from amo_main_control.domain.enums import TargetKind
from amo_main_control.domain.enums import VehicleState as S

_log = logging.getLogger(__name__)

GRAPH = load_graph()  # The shared F-17 map; stops S1-S4 are provisional.
SIM_PLACES = place_points(GRAPH)
HEADS = {k: (v['green_phase'], v['yellow_phase']) for k, v in GRAPH.signals.items()}
STOP_GAP_M = 0.03  # A car waiting at a red light stops this far before the line.
YELLOW_GO_M = 0.05  # Closer than this to the line on yellow: keep going.
STOPS = ('S1', 'S2', 'S3', 'S4')
SIM_VEHICLES = ('PINKY-01', 'PINKY-02', 'PINKY-03', 'PINKY-04')
_FULL_V, _EMPTY_V = 7.6, 6.8  # Pinky battery curve: 100 % and 0 %.
_READY_V = _EMPTY_V + 0.7 * (_FULL_V - _EMPTY_V)  # 70 % charging guard.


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
        self._trips: dict[
            int, tuple[VehicleCommand, Trip]
        ] = {}  # Car id -> (command, trip).
        self.signals = MockSignalController(HEADS)
        self.chargers: MockChargers | None = None

    def start(self, vehicle_nos: tuple[str, ...] = SIM_VEHICLES) -> None:
        for bay, vehicle_no in enumerate(vehicle_nos):
            if self.fms.store.vehicle_by_no(vehicle_no) is None:
                self.fms.add_vehicle(vehicle_no)
            car = self.link.connect(vehicle_no, 'DEPOT')
            car.x_m += 0.08 * bay  # Side by side in the depot forecourt.

    def step(self, dt: float) -> None:
        self._clock += dt
        elapse(self.fms.ctx, dt)
        self.signals.step(dt, self.fms.ctx.now())
        self.link.pump()
        for car in list(self.link.cars.values()):
            self._drive(car, dt)
            self._wait(car, dt)
        self.link.pump()
        if self.chargers:
            self.chargers.reserve_returns()
        self.link.publish_status(
            {
                command.command_id: trip.length - trip.travelled
                for command, trip in self._trips.values()
                if command.target_kind in (TargetKind.PICKUP, TargetKind.DEST)
            }
        )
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
        car.speed_mps = 0.0
        car.travel_seconds = None
        if car.drive is None or car.halted:
            return
        trip = self._trip(car)
        if trip is None:
            return
        lane = where(trip)[3]
        limit = GRAPH.speed_limit(lane) if lane else None
        travel = min(self.settings.speed_mps, limit or math.inf) * dt
        travel = min(travel, self._signal_room(trip))
        car.battery_v = max(_EMPTY_V, car.battery_v - self.settings.drain_v_per_s * dt)
        trip.travelled = min(trip.length, trip.travelled + travel)
        car.x_m, car.y_m, yaw, _ = where(trip)
        if travel > 0:
            car.yaw_rad, car.speed_mps = yaw, travel / dt
        if trip.travelled < trip.length:
            car.travel_seconds = (
                remaining_seconds(GRAPH, trip, self.settings.speed_mps)
                / self.settings.clock_rate
            )
            return
        del self._trips[car.vehicle_id]
        home = car.drive.target_kind == TargetKind.DEPOT
        self.link.arrive(car.vehicle_id)
        if home:
            if self.chargers:
                self.chargers.dock(car)
            else:
                self.link.dock(car.vehicle_id)

    def _trip(self, car: MockCar) -> Trip | None:
        """The trip for the car's current drive command, planned when it changes."""
        command, trip = self._trips.get(car.vehicle_id, (None, None))
        if command is car.drive and trip is not None:
            return trip
        pose = (car.x_m, car.y_m, car.yaw_rad)
        try:
            bay = self.chargers.target(car) if self.chargers else None
            trip = plan_trip(GRAPH, pose, car.drive.target_place_key, bay=bay)
        except (LookupError, ValueError) as error:
            _log.warning('No simulated route for %s: %s', car.vehicle_no, error)
            return None
        self._trips[car.vehicle_id] = (car.drive, trip)
        return trip

    def _signal_room(self, trip: Trip) -> float:
        """How far the car may go before the next stop line it must wait at."""
        for at, head in trip.stops:
            gap = at - trip.travelled
            if gap <= 0:
                continue
            light = self.signals.head_state(head)
            if light == 'GREEN' or (light == 'YELLOW' and gap < YELLOW_GO_M):
                return math.inf
            return max(0.0, gap - STOP_GAP_M)
        return math.inf

    def _wait(self, car: MockCar, dt: float) -> None:
        state, since = self._since.get(car.vehicle_id, (None, self._clock))
        if state is not car.state:
            self._since[car.vehicle_id] = (car.state, self._clock)
            since = self._clock
        waited = self._clock - since
        if car.state is S.CHARGING:
            increase = self.settings.charge_v_per_s * dt
            ready = waited >= self.settings.board_s
            if self.chargers:
                self.chargers.charge(car, increase, ready)
                return
            car.battery_v = min(_FULL_V, car.battery_v + increase)
            if car.battery_v >= _READY_V and ready:
                self.link.finish_charging(car.vehicle_id)
        elif self.settings.auto_passenger and waited >= self.settings.board_s:
            at_stop(self.fms, car, self.link.places)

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
