"""Concurrent requests through the FMS with PostgreSQL and four mock vehicles."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
from fms_world import build_world

from amo_main_control.adapters.db.store import PgStore
from amo_main_control.domain.enums import CheckKind, CheckResult, RequestStatus


def test_five_passengers_share_four_cars_without_double_booking(database) -> None:
    with psycopg.connect(database) as conn:
        conn.execute("""INSERT INTO users(id,name,contact,registered_at)
            SELECT n,'Test '||n,'test',now() FROM generate_series(4,5) AS n""")
    store = PgStore(database)
    try:
        fms, link, _, _, _ = build_world(store)
        for number in ('TEST-03', 'TEST-04'):
            fms.add_vehicle(number)
            car = link.connect(number, 'S3')
            link.publish_status()
            link.finish_charging(car.vehicle_id)

        barrier = Barrier(5, timeout=10)

        def call(user: int):
            barrier.wait()
            return fms.rides.request_ride(user, 'one-per-user', 'S1', 'S2')

        with ThreadPoolExecutor(max_workers=5) as pool:
            requests = list(pool.map(call, range(1, 6)))
        assert len(store.dispatches) == 4
        assert len({d.vehicle_id for d in store.dispatches.values()}) == 4
        (waiting,) = [r for r in requests if r.status == RequestStatus.WAITING_DISPATCH]
        link.pump()
        served = set()
        while len(served) < 5:
            pending = [r for r in requests if r.status == RequestStatus.ASSIGNED]
            assert pending
            for request in pending:
                dispatch = store.open_dispatch_of_request(request.id)
                for check in (CheckKind.BOARDING, CheckKind.ALIGHTING):
                    link.arrive(dispatch.vehicle_id)
                    link.pump()
                    fms.perception.on_passenger_check(
                        request.id,
                        dispatch.vehicle_id,
                        check,
                        CheckResult.CONFIRMED,
                        str(check),
                    )
                    link.pump()
                assert request.status == RequestStatus.COMPLETED
                served.add(request.id)
            assert waiting.status != RequestStatus.WAITING_DISPATCH
        assert len(store.dispatches) == 5
        with psycopg.connect(database) as conn:
            assert conn.execute("""SELECT count(*),count(DISTINCT user_id)
                FROM service_requests WHERE status='COMPLETED'""").fetchone() == (5, 5)
            assert conn.execute(
                'SELECT count(*) FROM dispatches WHERE ended_at IS NULL'
            ).fetchone() == (0,)
    finally:
        store.close()
