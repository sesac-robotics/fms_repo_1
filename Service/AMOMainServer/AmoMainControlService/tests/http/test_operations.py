"""Stage 4: GET /api/operations returns the snapshot the PyQt FMS draws."""

import psycopg
import pytest
from fms_world import build_world
from staff import signed_in

from amo_main_control.adapters.db.snapshot import PgOperations
from amo_main_control.domain.enums import StopReason

SIGNAL = """
INSERT INTO signal_latest VALUES ('TL-1', 'ALL_RED', 'HOLD', 'ALL_RED', 900, 5000,
    4000, 1000, 500, false, 7, 12345, 'HOLD ALL_RED', 'OK', now(), 1100, 0)
"""


@pytest.fixture
def api(database, open_store):
    world = build_world(open_store())
    with psycopg.connect(database) as conn:
        conn.execute(SIGNAL)
    with PgOperations(database) as operations:
        yield signed_in(operations), world


def snapshot(client) -> dict:
    client, auth = client
    response = client.get('/api/operations', headers=auth)
    assert response.status_code == 200
    return response.json()


def test_snapshot_has_every_key_the_fms_client_reads(api) -> None:
    client, (fms, link, _, car1, _) = api
    request = fms.rides.request_ride(1, 'k1', 'S1', 'S2')
    link.pump()
    link.publish_status()
    body = snapshot(client)
    assert set(body) == {'vehicles', 'requests', 'events', 'commands', 'signals'}
    vehicle = body['vehicles'][0]
    dispatch = fms.store.open_dispatch_of_request(request.id)
    assert vehicle.pop('batteryPercent') == pytest.approx(87.5)
    assert vehicle == {
        'id': car1.vehicle_id,
        'vehicleNo': 'PINKY-01',
        'status': 'TO_PICKUP',
        'reportedState': 'TO_PICKUP',
        'stateSince': '2026-12-08T09:00:00Z',
        'positionAt': '2026-12-08T09:00:00Z',
        'batteryVoltageV': None,
        'batteryLevel': None,
        'bay': None,
        'connection': 'CONNECTED',
        'stopReason': None,
        'xM': 0.653,
        'yM': 0.427,
        'yawRad': 0.0,
        'speedMps': 0.0,  # Command accepted, no measured motion yet.
        'dispatchEnabled': True,
        'needsOperator': False,
        'lastReportAt': '2026-12-08T09:00:00Z',
        'unavailableReason': None,  # Busy with a ride is not a fault.
    }
    assert body['commands'][0] | {'id': 0, 'issuedAt': '', 'settledAt': ''} == {
        'id': 0,
        'vehicle': 'PINKY-01',
        'type': 'MOVE_TO',
        'target': 'PICKUP S1',
        'status': 'ACCEPTED',
        'outcome': None,
        'issuedAt': '',
        'settledAt': '',
    }
    assert body['requests'] == [
        {
            'id': request.id,
            'pickup': 'S1',
            'destination': 'S2',
            'status': 'ASSIGNED',
            'passengerName': 'Test 1',
            'vehicleNo': 'PINKY-01',
            'serviceType': 'ONE_WAY',
            'servicePhase': 'TO_PICKUP',
            'rentalRemainingS': None,
            'rentalDurationS': None,
            'receivedAt': '2026-12-08T09:00:00Z',
            'assignedAt': '2026-12-08T09:00:00Z',
            'dispatchId': dispatch.id,
            'pickupEtaS': pytest.approx(dispatch.pickup_eta_s),
            'arrivalEtaS': None,
            'arrivalTarget': None,
            'arrivalReportedAt': None,
        }
    ]
    assert all(
        set(e) == {'id', 'time', 'type', 'vehicle', 'detail', 'requestId'}
        for e in body['events']
    )
    for event in body['events']:
        if event['type'] in {'DISPATCH_ASSIGNED', 'DEPARTED', 'COMMAND_RESULT'}:
            assert event['requestId'] == request.id
        elif event['type'] == 'CONNECTED':
            assert event['requestId'] is None
    types = [e['type'] for e in body['events']]
    assert {'DISPATCH_ASSIGNED', 'STATE_CHANGED', 'CONNECTED'} <= set(types)
    assert body['events'][0]['time'] == '2026-12-08T09:00:00Z'
    assert next(e for e in body['events'] if e['type'] == 'DEPARTED')['vehicle'] == (
        'PINKY-01'
    )


def test_active_car_and_its_passenger_survive_the_recent_history_cutoff(api) -> None:
    client, (fms, _, _, _, _) = api
    old = fms.rides.request_ride(1, 'active', 'S1', 'S2')
    for index in range(51):
        fms.rides.request_ride(2, str(index), 'S1', 'S2')
    requests = snapshot(client)['requests']
    assert requests[-1]['id'] == old.id
    assert requests[-1]['passengerName'] == 'Test 1'
    assert requests[-1]['vehicleNo'] == 'PINKY-01'


def test_snapshot_uses_the_reported_speed_after_movement(api) -> None:
    client, (fms, link, _, car, _) = api
    fms.rides.request_ride(1, 'moving', 'S1', 'S2')
    link.pump()
    car.speed_mps = 0.06
    link.publish_status()
    assert snapshot(client)['vehicles'][0]['speedMps'] == pytest.approx(0.06)


def test_signals_keep_the_shape_the_fms_client_parses(api) -> None:
    client, _ = api
    (signal,) = snapshot(client)['signals']
    assert signal['receivedAt'].endswith('Z')
    state = signal['state']
    assert (state['signalId'], state['phase'], state['mode']) == (
        'TL-1', 'ALL_RED', 'HOLD',
    )  # fmt: skip
    assert state['holdTarget'] == 'ALL_RED' and state['planPending'] is False
    assert state['plan'] == {
        'northGreenMs': 5000,
        'eastGreenMs': 4000,
        'yellowMs': 1000,
        'allRedMs': 500,
        'eastYellowMs': 1100,
        'partnerEastMs': 0,
    }


def test_stopped_vehicle_needs_the_operator(api) -> None:
    client, (fms, link, clock, car1, car2) = api
    link.emergency_stop(car1.vehicle_id, StopReason.OBSTACLE)
    link.cars.pop(car2.vehicle_id)
    clock.advance(11)
    link.publish_status()
    fms.tick()
    first, second = snapshot(client)['vehicles']
    assert (first['stopReason'], first['needsOperator']) == ('OBSTACLE', True)
    assert (second['connection'], second['needsOperator']) == ('DISCONNECTED', True)


def test_vehicle_without_a_usable_pose_does_not_break_the_snapshot(api) -> None:
    client, (_, link, _, car1, _) = api
    car1.x_m = float('nan')  # E.g. localization lost.
    link.publish_status()
    assert snapshot(client)['vehicles'][0]['xM'] is None


def test_vehicle_that_never_registered_is_shown_as_unknown(api) -> None:
    client, (fms, *_) = api
    fms.add_vehicle('PINKY-03')
    vehicle = snapshot(client)['vehicles'][2]
    assert (vehicle['status'], vehicle['connection']) == ('UNKNOWN', 'UNKNOWN')
    assert vehicle['xM'] is None and vehicle['batteryPercent'] is None
    assert vehicle['positionAt'] is vehicle['reportedState'] is None
    assert vehicle['stateSince'] is vehicle['bay'] is None


def test_without_a_snapshot_source_the_snapshot_is_closed() -> None:
    client, auth = signed_in(None)
    assert client.get('/api/operations', headers=auth).status_code == 503


def test_unreachable_database_is_503() -> None:
    with PgOperations('postgresql://127.0.0.1:1/none', timeout_s=0.5) as operations:
        client, auth = signed_in(operations)
        assert client.get('/api/operations', headers=auth).status_code == 503
