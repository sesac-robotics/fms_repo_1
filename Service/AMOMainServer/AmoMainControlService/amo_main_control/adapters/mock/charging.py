"""In-memory presentation of the F-17 depot. No hardware or database access."""

from dataclasses import replace

from amode_map.export import to_dict

from amo_main_control.adapters.mock.car import MockCar
from amo_main_control.adapters.mock.mock_vehicle import MockVehicleLink
from amo_main_control.application.dispatch_service import WAITING
from amo_main_control.application.fms import Fms
from amo_main_control.domain.enums import TargetKind, VehicleState
from amo_main_control.domain.facility import Allocation

Point = tuple[float, float]


def _centres(count: int) -> list[Point]:
    """Place four simulated chargers per row inside the shared depot polygon, in metres."""
    area = next(p for p in to_dict()['places'] if p['id'] == 'DEPOT')
    xs, ys = zip(*area['polygon'], strict=True)
    rows = 1 if count == 4 else 2
    dx, dy = (max(xs) - min(xs)) / 4, (max(ys) - min(ys)) / rows
    return [
        (min(xs) + (i % 4 + 0.5) * dx, max(ys) - (i // 4 + 0.5) * dy)
        for i in range(count)
    ]


class MockChargers:
    """One dedicated charge bay per demo vehicle, using Main Control's IF-10 rules."""

    def __init__(self, fms: Fms, link: MockVehicleLink, count: int) -> None:
        """Open an empty 4–8 car simulation with the first car already fully charged."""
        if not 4 <= count <= 8 or link.cars or fms.store.vehicles:
            raise ValueError('Expected an empty presentation fleet and 4–8 chargers')
        self.fms, self.link = fms, link
        self.bays: dict[int, tuple[str, Point]] = {}
        names = [f'C{i + 1}' for i in range(count)]
        fms.ctx.settings = replace(
            fms.ctx.settings,
            bays=frozenset((name, 'CHARGE') for name in names),
            redispatch_on_return=False,
        )
        points = _centres(count)
        fleet = [fms.add_vehicle(f'PINKY-{i + 1:02d}') for i in range(count)]
        for i, vehicle in enumerate(fleet):
            self.bays[vehicle.id] = names[i], points[i]
            # Start at the end of a return, before the first occupancy observation.
            car = link.connect(vehicle.vehicle_no, 'DEPOT', VehicleState.TO_DEPOT)
            car.battery_v = 7.6 if i == 0 else 7.32 - 0.02 * i
            self.dock(car)

    def _reserve(self, car: MockCar) -> Allocation:
        use = self.fms.store.current_use(car.vehicle_id)
        if use is None:
            name, _ = self.bays[car.vehicle_id]
            use = self.fms.depot.reserve(car.vehicle_id, name, 'CHARGE')
        return use

    def _observe(self, use: Allocation, event: str) -> None:
        self.fms.depot.observe(
            use.vehicle_id,
            use.place,
            f'demo-{use.id}-{event}',
            event,
            self.fms.ctx.now(),
        )

    def reserve_returns(self) -> None:
        """Keep each returning car out of dispatch until its own bay reports release."""
        for car in self.link.cars.values():
            if car.state is VehicleState.TO_DEPOT and not car.halted:
                self._reserve(car)

    def target(self, car: MockCar) -> Point | None:
        """Return the reserved final point in map metres only for depot drives."""
        if car.drive is None or car.drive.target_kind != TargetKind.DEPOT:
            return None
        self._reserve(car)
        return self.bays[car.vehicle_id][1]

    def dock(self, car: MockCar) -> None:
        """Report simulated occupancy and charger start before the charging state."""
        use = self._reserve(car)
        car.x_m, car.y_m = self.bays[car.vehicle_id][1]
        car.speed_mps = 0.0
        self._observe(use, 'OCCUPIED')
        self._observe(use, 'CHARGE_STARTED')
        self.link.dock(car.vehicle_id)

    def charge(self, car: MockCar, increase_v: float, ready: bool) -> None:
        """Apply this tick's volts. Release after dwell, filtered 70% and bay evidence."""
        with self.fms.store.transaction() as store:
            vehicle = store.vehicles[car.vehicle_id]
            use = store.current_use(car.vehicle_id)
            if not use:
                return
            if use.status == 'CHARGING':
                car.battery_v = min(7.6, car.battery_v + increase_v)
            if (
                not ready
                or (vehicle.battery.percent or 0) < 70
                or not vehicle.connected
                or vehicle.awaiting_restart
                or vehicle.stopped
            ):
                return
            # A single pending ride should not unplug every charger on the same tick.
            queued = sum(r.status in WAITING for r in store.requests.values())
            leaving = sum(a.status == 'ENDED' for a in store.allocations.values())
            requested = queued > leaving and vehicle.dispatch_enabled
        if use.status == 'CHARGING' and (car.battery_v >= 7.6 or requested):
            self._observe(use, 'CHARGE_ENDED')
        elif use.status == 'ENDED':
            self._observe(use, 'RELEASED')
            self.link.finish_charging(car.vehicle_id)
