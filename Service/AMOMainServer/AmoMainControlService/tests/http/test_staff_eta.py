"""Staff views may show the current customer ETA only for the same pose."""

from contextlib import ExitStack
from dataclasses import replace

from fastapi.testclient import TestClient
from fms_world import build_world

from amo_main_control.adapters.http.app import create_app
from amo_main_control.application.snapshot import MemoryOperations
from amo_main_control.application.snapshot_format import utc
from amo_main_control.application.staff_eta import with_arrivals
from amo_main_control.config import Settings
from amo_main_control.runtime import DEV_ADMIN_EMAIL, build


def _timing(row: dict) -> tuple:
    return row['arrivalEtaS'], row['arrivalTarget'], row['arrivalReportedAt']


def test_both_staff_endpoints_share_one_anchor_and_never_replace_pickup_eta():
    settings = Settings(
        simulation=True,
        sim_ride_every_s=0,
        sim_charging_bays=4,
        dev_password='local test',
    )
    with ExitStack() as stack:
        runtime = build(settings, stack)
        client = stack.enter_context(TestClient(create_app(runtime.staff)))
        token = runtime.staff.auth.login(DEV_ADMIN_EMAIL, settings.dev_password).token
        client.headers['Authorization'] = f'Bearer {token}'
        sim, fms = runtime.simulator, runtime.fleet
        for elapsed in (0, sim.settings.board_s, 0):
            sim.step(elapsed)
        ride = fms.rides.request_ride(1, 'one', 'S1', 'S2')
        assigned = runtime.staff.operations()['requests'][0]
        assert _timing(assigned) == (None, None, None)
        assert assigned['pickupEtaS'] > 0
        sim.step(0.1)
        trip = fms.rides.passenger_trip(1, ride.id)
        assert trip.arrival_eta_s > 0
        for path in ('/api/operations', '/api/browser/operations'):
            row = client.get(path).json()['requests'][0]
            assert _timing(row) == (
                trip.arrival_eta_s,
                'PICKUP',
                utc(trip.vehicle_position.reported_at),
            )
            assert row['pickupEtaS'] == assigned['pickupEtaS']
        car = fms.store.vehicle_by_no(trip.vehicle_no)
        fms.operator.stop(car.id, 1)
        sim.link.pump()
        for path in ('/api/operations', '/api/browser/operations'):
            row = client.get(path).json()['requests'][0]
            assert _timing(row) == (None, None, None)
            assert row['pickupEtaS'] == assigned['pickupEtaS']


def test_postgres_uses_live_reports_only_and_skips_overlapping_snapshot(
    database, open_store
):
    fms, link, clock, car, _ = build_world(open_store())
    fms.ctx.routes.map_frame = ('schematic', 'v0.2')
    ride = fms.rides.request_ride(1, 'eta', 'S1', 'S2')
    link.pump()
    earlier = MemoryOperations(fms.store)()
    clock.advance(1)
    fms.reports.on_status(
        replace(car.status(None), dispatch_id=car.drive.dispatch_id, speed_mps=0.1)
    )
    trip = fms.rides.passenger_trip(1, ride.id)
    assert trip.arrival_eta_s > 0
    delayed = with_arrivals(lambda: earlier, fms.ctx)()
    assert _timing(delayed['requests'][0]) == (None, None, None)
    with ExitStack() as stack:
        settings = Settings(db_dsn=database, jwt_secret='local-test-only-' * 3)
        runtime = build(settings, stack, fleet=fms)
        current = runtime.staff.operations()['requests'][0]
        assert _timing(current) == (
            trip.arrival_eta_s,
            'PICKUP',
            utc(trip.vehicle_position.reported_at),
        )
        clock.advance(3.1)
        stale = runtime.staff.operations()['requests'][0]
        assert _timing(stale) == (None, None, None)
        assert stale['pickupEtaS'] == current['pickupEtaS']
