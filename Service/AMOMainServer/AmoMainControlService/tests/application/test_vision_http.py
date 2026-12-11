"""IF-09 authentication, phase correlation and replay on both FMS stores."""

from datetime import timedelta

from fastapi.testclient import TestClient

from amo_main_control.adapters.http.app import create_app
from amo_main_control.adapters.http.vision import vision_router

PATH = '/internal/vision/observations'
KEY = 'local-vision-test-' * 2


def test_only_current_passenger_evidence_can_start_trip(world) -> None:
    fms, link, clock, car, other = world
    ride = fms.rides.request_ride(1, 'http-vision', 'S1', 'S2')
    link.pump()
    before = clock().isoformat()
    clock.advance(1)
    link.arrive(car.vehicle_id)
    link.pump()
    app = create_app()
    app.include_router(vision_router(fms.perception, KEY))
    check = dict(
        kind='BOARDING',
        tripId=ride.id,
        vehicleId=car.vehicle_id,
        profileUserId=1,
        checkKind='BOARDING',
        result='CONFIRMED',
        observationKey='image-1',
        resultKey='check-1',
        observedAt=clock().isoformat(),
        checkedAt=clock().isoformat(),
    )
    with TestClient(app) as client:
        assert client.post(PATH, json=check).status_code == 401
        client.headers['X-AMO-Vision-Key'] = KEY

        def send(**changes):
            return client.post(PATH, json=check | changes).status_code

        assert send(profileUserId=2) == 409
        assert send(vehicleId=other.vehicle_id) == 409
        assert send(checkKind='ALIGHTING') == 409
        assert send(observedAt=before) == 409
        assert send(checkedAt=(clock() + timedelta(seconds=1)).isoformat()) == 409
        assert send(observedAt='yesterday') == 422
        assert send(kind='NOT_SUPPORTED') == 422
        assert send(result='MISMATCH') == 204
        assert send() == 409
        assert send(observationKey='image-2') == 409
        assert ride.status == 'ASSIGNED'
        check.update(resultKey='check-2', observationKey='image-2')
        clock.advance(6)
        assert send() == 409
        check.update(observedAt=clock().isoformat(), checkedAt=clock().isoformat())
        assert send() == 204
        clock.advance(6)
        assert send() == 204
        assert send(result='UNKNOWN') == 409
        assert ride.status == 'IN_PROGRESS'
        assert [c.type for c in link.sent] == ['MOVE_TO', 'ENTER_WAIT', 'MOVE_TO']
