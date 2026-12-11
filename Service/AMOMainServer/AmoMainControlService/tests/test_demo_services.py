"""Exercise IF-01, IF-03, F-17 motion and simulated service evidence together."""

from contextlib import ExitStack
from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from amo_main_control.adapters.http.app import create_app
from amo_main_control.application.cargo_service import CargoObservation, confirm
from amo_main_control.application.operator_service import OperatorRefused
from amo_main_control.application.perception_service import CheckRejected
from amo_main_control.config import Settings
from amo_main_control.domain.cargo import LOAD, CargoStep
from amo_main_control.domain.enums import CheckKind, CheckResult, VehicleState
from amo_main_control.runtime import Runtime, build

RENT = dict(pickup='S2', serviceType='RENT', rentalDurationS=60, idempotencyKey='r')
CARGO = dict(pickup='S1', destination='S2', serviceType='CARGO', idempotencyKey='c')


@pytest.fixture
def demo():
    with ExitStack() as stack:
        runtime = build(
            Settings(simulation=True, sim_ride_every_s=0, sim_charging_bays=4), stack
        )
        sim = runtime.simulator
        for elapsed in (0, sim.settings.board_s, 0):
            sim.step(elapsed)
        api = runtime.passenger
        api.auth.accounts.add(
            'test@example.test', 'Kim', 'PASSENGER', 'pw', profile_user_id=1
        )
        token = api.auth.login('test@example.test', 'pw').token
        with TestClient(create_app(passenger=api)) as client:
            client.headers['Authorization'] = f'Bearer {token}'
            yield runtime, client


def until(runtime: Runtime, phase: str) -> dict:
    """Wait up to 200 simulated seconds and cross-check both service views."""
    for _ in range(400):
        runtime.simulator.step(0.5)
        row = runtime.fleet.rides.passenger_trips(1)[0]
        if row.service_phase == phase:
            staff = runtime.staff.operations()['requests'][0]
            assert staff['servicePhase'] == phase
            assert staff['rentalRemainingS'] == row.rental_remaining_s
            assert staff['destination'] == row.destination
            assert staff['serviceType'] == row.service_type
            return staff
    pytest.fail(f'Expected {phase}, last state {row.service_phase}')


def test_request_validation_and_idempotency(demo) -> None:
    runtime, client = demo
    for bad in (
        {**RENT, 'rentalDurationS': 0},
        {**RENT, 'destination': 'S3'},
        {**CARGO, 'rentalDurationS': 60},
        {**CARGO, 'destination': None},
    ):
        assert client.post('/api/rides', json=bad).status_code == 400
    assert (
        client.post('/api/rides', json={**RENT, 'rentalDurationS': '60'}).status_code
        == 422
    )
    for _ in range(2):
        assert client.post('/api/rides', json=RENT).status_code == 201
    for changed in ({**RENT, 'rentalDurationS': 120}, {**CARGO, 'idempotencyKey': 'r'}):
        assert client.post('/api/rides', json=changed).status_code == 409
    assert len(runtime.fleet.store.requests) == 1


def test_early_return_hides_destination_until_handover(demo) -> None:
    runtime, client = demo
    booked = client.post('/api/rides', json=RENT).json()['ride']
    assert booked['destination'] is None and booked['rentalRemainingS'] is None
    assert until(runtime, 'WAIT_BOARDING')['destination'] is None
    moving = until(runtime, 'TO_DEST')
    assert moving['destination'] == 'S3'
    runtime.simulator.step(0.1)
    assert runtime.fleet.rides.passenger_trips(1)[0].remaining_distance_m is None
    assert moving['rentalDurationS'] == moving['rentalRemainingS'] == 60
    assert until(runtime, 'RETURN_WAIT')['rentalRemainingS'] > 0
    assert until(runtime, 'COMPLETED')['vehicleNo'] is None
    trip = client.get('/api/me/trips').json()['trips'][0]
    assert trip['servicePhase'] == 'COMPLETED' and trip['vehiclePosition'] is None
    assert 0 < trip['rentalRemainingS'] < trip['rentalDurationS']


def test_expiry_does_not_imply_a_stop_or_release(demo) -> None:
    runtime, client = demo
    client.post('/api/rides', json=RENT)
    moving = until(runtime, 'TO_DEST')
    fms = runtime.fleet
    car = fms.store.vehicle_by_no(moving['vehicleNo'])
    fms.operator.stop(car.id, 1)
    for _ in range(65):
        runtime.simulator.step(1)
    assert fms.rides.passenger_trips(1)[0].rental_remaining_s == 0
    assert car.state == VehicleState.TO_DEST
    assert sum(e.type == 'RENTAL_EXPIRED' for e in fms.store.events) == 1
    fms.operator.resume(car.id, 1)
    assert until(runtime, 'RETURN_WAIT')['rentalRemainingS'] == 0
    assert car.state == VehicleState.RETURN_WAIT
    until(runtime, 'COMPLETED')
    assert car.state == VehicleState.TO_DEPOT


def test_cargo_uses_cart_evidence_and_returns_to_charge(demo) -> None:
    runtime, client = demo
    assert client.post('/api/rides', json=CARGO).status_code == 201
    until(runtime, 'TO_CARGO_DEPOT')
    row = until(runtime, 'COUPLE_WAIT')
    fms = runtime.fleet
    car = fms.store.vehicle_by_no(row['vehicleNo'])
    ride = fms.store.requests[row['id']]
    evidence = CargoObservation(
        car.id, row['dispatchId'], ride.cart_id, LOAD, CargoStep.COUPLE
    )
    for invalid in (
        replace(evidence, place='S1'),
        replace(evidence, dispatch_id=0),
        replace(evidence, cart_id='different'),
        replace(evidence, step=CargoStep.LOAD),
    ):
        assert not confirm(fms.ctx, invalid)
    with pytest.raises(OperatorRefused, match='CARGO_RECOVERY_REQUIRED'):
        fms.operator.recall(car.id, 1)
    until(runtime, 'TO_PICKUP')
    until(runtime, 'WAIT_HANDOFF')
    with pytest.raises(CheckRejected):
        fms.perception.on_passenger_check(
            ride.id, car.id, CheckKind.BOARDING, CheckResult.CONFIRMED, 'bad'
        )
    for phase in (
        'IN_TRANSIT',
        'DELIVERING',
        'TO_DECOUPLE',
        'DECOUPLE_WAIT',
        'COMPLETED',
    ):
        until(runtime, phase)
    events = [e.type for e in fms.store.events if e.request_id == ride.id]
    assert [kind for kind in events if kind in CargoStep] == list(CargoStep)
    assert not any(kind.startswith('PASSENGER_') for kind in events)
    for _ in range(200):
        runtime.simulator.step(0.5)
        if car.state == VehicleState.CHARGING:
            break
    assert car.state == VehicleState.CHARGING
    assert fms.store.current_use(car.id).status == 'CHARGING'


@pytest.mark.parametrize(
    'service,phase', [('ONE_WAY', 'TO_DEST'), ('CARGO', 'IN_TRANSIT')]
)
def test_remaining_metres_match_only_the_current_fresh_route(
    demo, service, phase
) -> None:
    runtime, client = demo
    sim = runtime.simulator
    booked = client.post('/api/rides', json={**CARGO, 'serviceType': service})
    assert booked.json()['ride']['remainingDistanceMeters'] is None
    current = until(runtime, phase)
    car = runtime.fleet.store.vehicle_by_no(current['vehicleNo'])

    def metres() -> float | None:
        return client.get('/api/me/trips').json()['trips'][0]['remainingDistanceMeters']

    sim.step(0.1)
    command, trip = sim._trips[car.id]
    assert command.dispatch_id == current['dispatchId']
    assert metres() == pytest.approx(trip.length - trip.travelled)
    car.position_at -= timedelta(seconds=4)
    assert metres() is None
    sim.step(0.1)
    car.position_dispatch_id = -1
    assert metres() is None
    sim.step(0.1)
    assert metres() == pytest.approx(trip.length - trip.travelled)
    runtime.fleet.operator.stop(car.id, 1)
    sim.link.pump()
    assert metres() is None
    runtime.fleet.operator.resume(car.id, 1)
    sim.link.pump()
    assert metres() is None
    sim.step(0.1)
    assert metres() == pytest.approx(trip.length - trip.travelled)
    until(runtime, 'STOPPED_WAIT' if service == 'ONE_WAY' else 'DELIVERING')
    assert metres() is None
    until(runtime, 'COMPLETED')
    assert metres() is None
