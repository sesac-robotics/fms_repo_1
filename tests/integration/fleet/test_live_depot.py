"""Drive the presentation at simulated time without opening either client."""

import math
from contextlib import ExitStack

import pytest
from amo_main_control.config import Settings
from amo_main_control.runtime import ConfigError, build
from amode_map.export import to_dict
from live import demo_runtime


def test_four_cars_start_in_the_depot_and_charge_before_going_available() -> None:
    """One charged car can depart, the other three have real simulated bay records."""
    area = next(p for p in to_dict()['places'] if p['id'] == 'DEPOT')
    xs, ys = zip(*area['polygon'], strict=True)
    with ExitStack() as stack:
        runtime = demo_runtime(stack, 'test')
        view = runtime.staff.operations()
        assert len(view['vehicles']) == 4
        assert [v['status'] for v in view['vehicles']] == ['IDLE'] + ['CHARGING'] * 3
        for i, car in enumerate(view['vehicles'], 1):
            assert min(xs) < car['xM'] < max(xs)
            assert min(ys) < car['yM'] < max(ys)
            assert car['speedMps'] == 0
            if i > 1:
                assert car['bay']['place'] == f'C{i}'
                assert car['bay']['status'] == 'CHARGING'
                assert car['batteryPercent'] < 70
        for _ in range(10):
            runtime.simulator.step(0.1)
        second = runtime.staff.operations()['vehicles'][1]
        assert second['batteryPercent'] > view['vehicles'][1]['batteryPercent']
        assert second['bay']['status'] == 'CHARGING'


def test_return_is_continuous_and_charge_stop_does_not_release_a_car() -> None:
    """Even a queued ride cannot take the returning car before release."""
    with ExitStack() as stack:
        runtime = demo_runtime(stack, 'test')
        sim, fms = runtime.simulator, runtime.fleet
        first, *others = sim.link.cars.values()
        for car in others:
            fms.operator.set_dispatch(car.vehicle_id, False, 1)
        start = first.x_m, first.y_m
        trip = fms.rides.request_ride(1, 'first', 'S1', 'S2')
        second = fms.rides.request_ride(2, 'waiting', 'S2', 'S3')
        assert second.status == 'WAITING_DISPATCH'
        stages = []
        before = start
        for _ in range(1600):
            sim.step(0.1)
            point = first.x_m, first.y_m
            assert math.dist(before, point) <= sim.settings.speed_mps * 0.1 + 1e-6
            before = point
            use = fms.store.current_use(first.vehicle_id)
            if use and (not stages or use.status != stages[-1]):
                stages.append(use.status)
                if use.status == 'CHARGING':
                    assert point == pytest.approx(start)
                    assert first.speed_mps == 0
                if use.status == 'ENDED':
                    assert fms.store.vehicles[first.vehicle_id].battery.percent >= 70
            if second.status == 'ASSIGNED':
                assert not use
                break
            if use:
                assert second.status == 'WAITING_DISPATCH'
        assert trip.status == 'COMPLETED' and second.status == 'ASSIGNED'
        assert stages == ['RESERVED', 'CHARGING', 'ENDED']
        evidence = [
            e.type
            for e in fms.store.events
            if e.vehicle_id == first.vehicle_id and e.type.startswith('SLOT_')
        ]
        assert evidence[-4:] == [
            'SLOT_OCCUPIED',
            'SLOT_CHARGE_STARTED',
            'SLOT_CHARGE_ENDED',
            'SLOT_RELEASED',
        ]


def test_presentation_bays_cannot_access_a_database() -> None:
    """Refuse a database-backed settings mix before opening any external resources."""
    with ExitStack() as stack, pytest.raises(ConfigError, match='in-memory'):
        build(
            Settings(simulation=True, sim_charging_bays=4, db_dsn='must not connect'),
            stack,
        )
