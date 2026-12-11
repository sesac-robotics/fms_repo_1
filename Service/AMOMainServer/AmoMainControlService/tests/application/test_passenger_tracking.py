"""Both stores must expose a fresh sample only to the current assignment's owner."""

import pytest
from fms_world import build_world, start_fms

from amo_main_control.application.ride_service import NotFound
from amo_main_control.application.snapshot import MemoryOperations

TEST_FRAME = ('schematic', 'v0.2')


def test_only_the_owner_sees_a_fresh_pose_for_their_current_dispatch(world) -> None:
    fms, link, clock, car, other = world
    fms.ctx.routes.map_frame = TEST_FRAME
    ride = fms.rides.request_ride(1, 'a', 'S1', 'S2')
    second = fms.rides.request_ride(2, 'b', 'S1', 'S2')
    assert fms.rides.passenger_trip(1, ride.id).vehicle_position is None
    link.pump()
    link.publish_status()
    (first_view,) = fms.rides.passenger_trips(1)
    assert first_view.id == ride.id
    assert first_view.vehicle_no == car.vehicle_no
    with pytest.raises(NotFound):
        fms.rides.passenger_trip(2, ride.id)
    pose = first_view.vehicle_position
    assert (pose.x_m, pose.y_m) == (car.x_m, car.y_m)
    assert pose.reported_at == clock()
    assert (pose.map_id, pose.map_version) == TEST_FRAME
    other_pose = fms.rides.passenger_trip(2, second.id).vehicle_position
    assert (other_pose.x_m, other_pose.y_m) == (other.x_m, other.y_m)
    fms.rides.cancel(ride.id, 1)
    assert fms.rides.passenger_trip(1, ride.id).vehicle_position is None


def test_events_do_not_refresh_position_and_a_new_epoch_clears_it(world) -> None:
    fms, link, clock, car, _ = world
    fms.ctx.routes.map_frame = TEST_FRAME
    ride = fms.rides.request_ride(1, 'a', 'S1', 'S2')
    link.pump()
    link.publish_status()
    clock.advance(3)
    assert fms.rides.passenger_trip(1, ride.id).vehicle_position is not None
    clock.advance(0.1)
    fms.operator.stop(car.vehicle_id, 1)
    link.pump()
    assert fms.store.vehicles[car.vehicle_id].last_report_at == clock()
    assert fms.rides.passenger_trip(1, ride.id).vehicle_position is None
    link.publish_status()
    assert fms.rides.passenger_trip(1, ride.id).vehicle_position is not None
    link.connect(car.vehicle_no, 'S3')
    assert fms.rides.passenger_trip(1, ride.id).vehicle_position is None


def test_unknown_frame_unusable_or_disconnected_taxi_omits_the_marker(world) -> None:
    fms, link, _, car, _ = world
    request = fms.rides.request_ride(1, 'a', 'S1', 'S2')
    link.pump()
    link.publish_status()
    assert fms.rides.passenger_trip(1, request.id).vehicle_position is None
    fms.ctx.routes.map_frame = TEST_FRAME
    with fms.store.transaction() as store:
        store.vehicles[car.vehicle_id].connected = False
    assert fms.rides.passenger_trip(1, request.id).vehicle_position is None
    car.x_m = float('nan')
    link.publish_status()
    assert fms.rides.passenger_trip(1, request.id).vehicle_position is None


def test_new_dispatch_cannot_reuse_the_previous_taxis_last_pose(world) -> None:
    fms, link, _, car, other = world
    fms.ctx.routes.map_frame = TEST_FRAME
    ride = fms.rides.request_ride(1, 'a', 'S1', 'S2')
    link.pump()
    link.publish_status()
    fms.operator.recall(car.vehicle_id, 1)
    switched = fms.rides.passenger_trip(1, ride.id)
    assert switched.vehicle_no == other.vehicle_no
    assert switched.vehicle_position is None
    link.pump()
    link.publish_status()
    assert fms.rides.passenger_trip(1, ride.id).vehicle_position.x_m == other.x_m


def test_active_dispatch_stays_visible_beyond_latest_fifty_requests(world) -> None:
    fms, _, _, car, _ = world
    active = fms.rides.request_ride(1, 'old', 'S1', 'S2')
    for i in range(51):
        fms.rides.request_ride(2, str(i), 'S1', 'S2')
    snapshot = MemoryOperations(fms.store)()
    assert snapshot['requests'][-1]['id'] == active.id
    assert snapshot['requests'][-1]['vehicleNo'] == car.vehicle_no
    assert snapshot['requests'][-1]['passengerName'] is None


def test_restart_restores_sample_time_and_dispatch_without_extending_ttl(
    open_store,
) -> None:
    fms, link, clock, _, _ = build_world(open_store())
    fms.ctx.routes.map_frame = TEST_FRAME
    request = fms.rides.request_ride(1, 'a', 'S1', 'S2')
    link.pump()
    link.publish_status()
    pose = fms.rides.passenger_trip(1, request.id).vehicle_position
    fms.store.close()
    clock.advance(2)
    restarted = start_fms(link, clock, open_store())
    restarted.ctx.routes.map_frame = TEST_FRAME
    assert restarted.rides.passenger_trip(1, request.id).vehicle_position == pose
    clock.advance(2)
    assert restarted.rides.passenger_trip(1, request.id).vehicle_position is None
