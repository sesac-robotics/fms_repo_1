"""IF-10 occupancy, charging and release with the shared mock vehicle fixture."""

from dataclasses import replace
from datetime import timedelta

import pytest

from amo_main_control.domain.enums import CheckKind, CheckResult
from amo_main_control.domain.facility import Allocation


def _returning(world):
    fms, link, clock, car, _ = world
    ride = fms.rides.request_ride(1, 'bay', 'S1', 'S2')
    link.pump()
    for check in (CheckKind.BOARDING, CheckKind.ALIGHTING):
        link.arrive(car.vehicle_id)
        link.pump()
        fms.perception.on_passenger_check(
            ride.id, car.vehicle_id, check, CheckResult.CONFIRMED, str(check)
        )
        link.pump()
    link.arrive(car.vehicle_id)
    # Reuse a seeded place as a test-only bay. No change to the field map.
    fms.ctx.settings = replace(fms.ctx.settings, bays=frozenset({('S4', 'CHARGE')}))
    return fms, link, clock, car.vehicle_id


def test_sensor_evidence_and_release(world) -> None:
    fms, link, clock, vehicle = _returning(world)
    depot = fms.depot
    with pytest.raises(ValueError):
        depot.reserve(vehicle, 'S1', 'CHARGE')
    use = depot.reserve(vehicle, 'S4', 'CHARGE')
    with pytest.raises(ValueError):
        depot.reserve(vehicle, 'S4', 'CHARGE')
    assert use.entered is None
    clock.advance(1)
    with pytest.raises(ValueError):
        depot.observe(vehicle, 'S3', 'entry', 'OCCUPIED', clock())
    with pytest.raises(ValueError):
        depot.observe(vehicle, 'S4', 'bad', 'CHARGE_STARTED', clock())
    assert depot.observe(vehicle, 'S4', 'entry', 'OCCUPIED', clock())
    assert not depot.observe(vehicle, 'S4', 'entry', 'OCCUPIED', clock())
    with pytest.raises(ValueError):
        depot.observe(vehicle, 'S4', 'entry', 'RELEASED', clock())
    clock.advance(1)
    depot.observe(vehicle, 'S4', 'start', 'CHARGE_STARTED', clock())
    link.dock(vehicle)
    clock.advance(1)
    with pytest.raises(ValueError):
        depot.observe(vehicle, 'S4', 'exit', 'RELEASED', clock())
    depot.observe(vehicle, 'S4', 'stop', 'CHARGE_ENDED', clock())
    assert fms.store.current_use(vehicle) is use
    link.finish_charging(vehicle)
    assert fms.store.vehicles[vehicle].state == 'CHARGING'
    clock.advance(1)
    with pytest.raises(ValueError):
        depot.observe(vehicle, 'S4', 'exit', 'RELEASED', clock() - timedelta(seconds=6))
    depot.observe(vehicle, 'S4', 'exit', 'RELEASED', clock())
    assert use.entered < use.released and not fms.store.current_use(vehicle)


def test_parking_has_no_charger(world) -> None:
    _, _, clock, car, _ = world
    bay = Allocation(1, car.vehicle_id, 'P1', 'PARK', clock())
    clock.advance(1)
    bay.observe('OCCUPIED', clock())
    clock.advance(1)
    with pytest.raises(ValueError):
        bay.observe('CHARGE_STARTED', clock())
    bay.observe('RELEASED', clock())
    assert bay.status == 'RELEASED'
