"""End-to-end taxi ride with mock vehicles (no DB, no ROS, no motion)."""

from datetime import UTC, datetime, timedelta

import pytest

from amo_main_control.adapters.mock.mock_vehicle import MockVehicleLink
from amo_main_control.adapters.mock.routes import StraightLineRoutes
from amo_main_control.application.fms import Fms
from amo_main_control.application.messages import VehicleEventReport
from amo_main_control.application.perception_service import CheckRejected
from amo_main_control.application.ride_service import (
    AlreadyBoarded,
    IdempotencyConflict,
)
from amo_main_control.domain.enums import (
    CheckKind,
    CheckResult,
    CommandStatus,
    CommandType,
    DispatchStatus,
    RequestStatus,
    ResultCode,
    VehicleEventType,
    VehicleState,
    WaitReason,
)

# v0.2 schematic coordinates of S1-S4 (demo seed); DEPOT is a placeholder.
PLACES = {
    'S1': (0.516, 0.913),
    'S2': (1.843, 0.913),
    'S3': (0.653, 0.427),
    'S4': (2.085, 0.255),
    'DEPOT': (0.2, 0.2),
}


class Clock:
    def __init__(self) -> None:
        self.t = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += timedelta(seconds=seconds)


@pytest.fixture
def world():
    clock = Clock()
    link = MockVehicleLink(PLACES)
    fms = Fms(link, StraightLineRoutes(PLACES, speed_mps=0.1), clock)
    link.attach(fms.reports, fms.links)
    for no in ('PINKY-01', 'PINKY-02'):
        fms.add_vehicle(no)
    car1 = link.connect('PINKY-01', 'S3')
    car2 = link.connect('PINKY-02', 'S4')
    link.publish_status()
    for car in (car1, car2):
        link.finish_charging(car.vehicle_id)
    return fms, link, clock, car1, car2


def test_full_taxi_ride(world) -> None:
    fms, link, _, car1, car2 = world
    request = fms.rides.request_ride(1, 'k1', 'S1', 'S2')
    dispatch = fms.store.open_dispatch_of_request(request.id)
    assert dispatch is not None and dispatch.vehicle_id == car1.vehicle_id  # nearer
    assert request.status is RequestStatus.ASSIGNED
    assert link.sent[-1].type is CommandType.MOVE_TO

    link.pump()
    vehicle = fms.store.vehicles[car1.vehicle_id]
    assert vehicle.state is VehicleState.TO_PICKUP

    link.arrive(car1.vehicle_id)  # ARRIVED -> FMS sends ENTER_WAIT
    link.pump()
    assert vehicle.state is VehicleState.WAIT_BOARDING

    fms.perception.on_passenger_check(
        request.id, car1.vehicle_id, CheckKind.BOARDING, CheckResult.CONFIRMED
    )
    assert request.status is RequestStatus.IN_PROGRESS
    link.pump()
    assert vehicle.state is VehicleState.TO_DEST

    link.arrive(car1.vehicle_id)
    link.pump()
    assert vehicle.state is VehicleState.STOPPED_WAIT

    fms.perception.on_passenger_check(
        request.id, car1.vehicle_id, CheckKind.ALIGHTING, CheckResult.CONFIRMED
    )
    assert request.status is RequestStatus.COMPLETED
    assert dispatch.status is DispatchStatus.COMPLETED
    link.pump()
    assert vehicle.state is VehicleState.TO_DEPOT

    codes = [e.result_code for e in fms.store.events if e.producer == 'VEHICLE']
    assert set(codes) == {ResultCode.APPLIED}
    assert all(
        c.status is CommandStatus.COMPLETED
        for c in fms.store.commands.values()
        if c.type is CommandType.ENTER_WAIT
    )


def test_same_key_returns_the_first_request_and_different_body_conflicts(
    world,
) -> None:
    fms, *_ = world
    first = fms.rides.request_ride(1, 'k1', 'S1', 'S2')
    assert fms.rides.request_ride(1, 'k1', 'S1', 'S2') is first
    with pytest.raises(IdempotencyConflict):
        fms.rides.request_ride(1, 'k1', 'S1', 'S4')


def test_third_request_waits_then_gets_the_freed_vehicle(world) -> None:
    fms, link, *_ = world
    fms.rides.request_ride(1, 'a', 'S1', 'S2')
    fms.rides.request_ride(2, 'b', 'S3', 'S4')
    third = fms.rides.request_ride(3, 'c', 'S2', 'S1')
    assert third.status is RequestStatus.WAITING_DISPATCH
    assert third.wait_reason is WaitReason.NO_AVAILABLE_VEHICLE

    first = next(r for r in fms.store.requests.values() if r.idempotency_key == 'a')
    link.pump()
    fms.rides.cancel(first.id, 1)  # Before boarding: allowed, vehicle returns.
    link.pump()  # Vehicle reports TO_DEPOT -> dispatch runs again.
    assert third.status is RequestStatus.ASSIGNED  # Returning vehicle reassigned.


def test_cancel_after_boarding_is_refused(world) -> None:
    fms, link, _, car1, _ = world
    request = fms.rides.request_ride(1, 'k1', 'S1', 'S2')
    link.pump()
    link.arrive(car1.vehicle_id)
    link.pump()
    fms.perception.on_passenger_check(
        request.id, car1.vehicle_id, CheckKind.BOARDING, CheckResult.CONFIRMED
    )
    with pytest.raises(AlreadyBoarded):
        fms.rides.cancel(request.id, 1)


def test_boarding_before_arrival_is_rejected(world) -> None:
    fms, link, _, car1, _ = world
    request = fms.rides.request_ride(1, 'k1', 'S1', 'S2')
    link.pump()
    with pytest.raises(CheckRejected):
        fms.perception.on_passenger_check(
            request.id, car1.vehicle_id, CheckKind.BOARDING, CheckResult.CONFIRMED
        )


def test_reconnect_expires_old_commands_and_waits_for_restart_approval(world) -> None:
    fms, link, _, car1, car2 = world
    fms.rides.request_ride(1, 'k1', 'S1', 'S2')  # Goes to car1, not yet pumped.
    old = [c for c in fms.store.commands.values() if c.vehicle_id == car1.vehicle_id]
    car1 = link.connect('PINKY-01', 'S3')  # Reconnect: new epoch.
    assert all(c.status is CommandStatus.EXPIRED for c in old)
    link.pump()  # The old MOVE_TO is not executed by the new epoch.
    assert fms.store.vehicles[car1.vehicle_id].state is VehicleState.IDLE
    assert fms.store.vehicles[car1.vehicle_id].awaiting_restart

    # A late report from the old epoch is refused but kept as an event.
    code = fms.reports.on_event(
        VehicleEventReport(
            event_key='late-1',
            vehicle_id=car1.vehicle_id,
            dispatch_id=0,
            command_id=0,
            epoch=old[0].epoch,
            seq=999,
            type=VehicleEventType.ARRIVED,
        )
    )
    assert code is ResultCode.STALE_EPOCH
    assert fms.store.events[-1].result_code is ResultCode.STALE_EPOCH
    fms.links.approve_restart(car1.vehicle_id)
    assert not fms.store.vehicles[car1.vehicle_id].awaiting_restart


def test_silent_vehicle_is_marked_link_lost(world) -> None:
    fms, link, clock, car1, _ = world
    clock.advance(5)
    lost = fms.links.check_links()
    assert car1.vehicle_id in lost
    assert not fms.store.vehicles[car1.vehicle_id].connected
    request = fms.rides.request_ride(1, 'k1', 'S1', 'S2')
    assert request.status is RequestStatus.WAITING_DISPATCH  # No connected vehicle.
