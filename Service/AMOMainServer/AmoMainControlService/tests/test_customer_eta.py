"""IF-01 moving ETAs for the regular simulator and the two-speed presentation."""

from contextlib import ExitStack
from math import ceil

import pytest
from fastapi.testclient import TestClient

from amo_main_control.adapters.http.app import create_app
from amo_main_control.adapters.mock.simulator import GRAPH
from amo_main_control.adapters.mock.trips import Trip, remaining_seconds
from amo_main_control.application.snapshot_format import utc
from amo_main_control.config import Settings
from amo_main_control.runtime import build


@pytest.mark.parametrize('bays,rate', [(0, 1), (4, 2)])
@pytest.mark.parametrize('service', ['ONE_WAY', 'RENT', 'CARGO'])
def test_arrival_contract_covers_only_moving_customer_legs(service, bays, rate):
    with ExitStack() as stack:
        runtime = build(
            Settings(simulation=True, sim_ride_every_s=0, sim_charging_bays=bays), stack
        )
        sim, api = runtime.simulator, runtime.passenger
        for elapsed in (0, sim.settings.board_s, 0):
            sim.step(elapsed)
        api.auth.accounts.add(
            'rider@example.test', 'Kim', 'PASSENGER', 'pw', profile_user_id=1
        )
        token = api.auth.login('rider@example.test', 'pw').token
        client = stack.enter_context(TestClient(create_app(passenger=api)))
        client.headers['Authorization'] = f'Bearer {token}'
        body = dict(pickup='S1', serviceType=service, idempotencyKey='eta')
        if service == 'RENT':
            body['rentalDurationS'] = 60
        else:
            body['destination'] = 'S2'
        booked = client.post('/api/rides', json=body).json()['ride']
        assert booked['arrivalEtaS'] is booked['arrivalTarget'] is None
        seen = set()
        for _ in range(1100):
            sim.step(0.2)
            row = api.rides.passenger_trip(1, int(booked['id']))
            if row.status == 'COMPLETED':
                assert row.arrival_eta_s is row.arrival_target is None
                break
            car = runtime.fleet.store.vehicle_by_no(row.vehicle_no)
            if (
                car is None
                or row.service_phase not in ('TO_PICKUP', 'TO_DEST', 'IN_TRANSIT')
                or car.speed_mps == 0
            ):
                assert row.arrival_eta_s is row.arrival_target is None
                continue
            target = 'PICKUP' if row.service_phase == 'TO_PICKUP' else 'DESTINATION'
            command, trip = sim._trips[car.id]
            assert command.target_place_key == ('S1' if target == 'PICKUP' else 'S2')
            seconds = remaining_seconds(GRAPH, trip, sim.settings.speed_mps)
            assert row.arrival_target == target
            assert row.arrival_eta_s == ceil(seconds / rate)
            if target in seen:
                continue
            seen.add(target)
            data = client.get('/api/me/trips').json()['trips'][0]
            assert data['arrivalTarget'] == target
            assert data['arrivalEtaS'] == row.arrival_eta_s > 0
            assert data['vehiclePosition']['reportedAt'] == utc(car.position_at)
            staff = runtime.staff.operations()['requests'][0]
            assert staff['arrivalEtaS'] == data['arrivalEtaS']
            assert staff['arrivalTarget'] == data['arrivalTarget']
            assert staff['arrivalReportedAt'] == data['vehiclePosition']['reportedAt']
            if target == 'PICKUP' or service == 'RENT':
                assert data['remainingDistanceMeters'] is None
            else:
                assert data['remainingDistanceMeters'] == pytest.approx(
                    trip.length - trip.travelled
                )
        else:
            pytest.fail('The simulated ride did not finish')
        assert seen == {'PICKUP', 'DESTINATION'}


def test_remaining_time_counts_each_untravelled_lane_at_its_own_speed():
    slow = next(key for key in GRAPH.lanes if GRAPH.speed_limit(key) == 0.06)
    trip = Trip(
        'S1', [(0, 0), (1, 0), (1.6, 0)], [0, 1, 1.6], [None, slow], travelled=0.5
    )
    assert remaining_seconds(GRAPH, trip, 0.1) == pytest.approx(5 + 10)
    trip.travelled = 1.3
    assert remaining_seconds(GRAPH, trip, 0.1) == pytest.approx(5)
    trip.travelled = 1.6
    assert remaining_seconds(GRAPH, trip, 0.1) == 0
