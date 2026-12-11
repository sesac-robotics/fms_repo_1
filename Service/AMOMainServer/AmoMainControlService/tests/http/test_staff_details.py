"""Read-only detail projections preserve identities and facility evidence."""

from dataclasses import replace

import psycopg
from fms_world import build_world

from amo_main_control.adapters.db.snapshot import PgOperations
from amo_main_control.application.snapshot import MemoryOperations
from amo_main_control.domain.enums import CheckKind, CheckResult


def test_bay_stage_and_assignment_end_are_independent(database, open_store) -> None:
    fms, link, clock, car, _ = build_world(open_store())
    fms.ctx.settings = replace(fms.ctx.settings, bays=frozenset({('S4', 'CHARGE')}))
    request = fms.rides.request_ride(1, 'details', 'S1', 'S2')
    link.pump()
    for kind in (CheckKind.BOARDING, CheckKind.ALIGHTING):
        link.arrive(car.vehicle_id)
        link.pump()
        fms.perception.on_passenger_check(
            request.id, car.vehicle_id, kind, CheckResult.CONFIRMED, str(kind)
        )
        link.pump()
    link.arrive(car.vehicle_id)
    fms.depot.reserve(car.vehicle_id, 'S4', 'CHARGE')
    memory = MemoryOperations(fms.store)
    with PgOperations(database) as saved:
        for read in (memory, saved):
            view = read()
            ride = view['requests'][0]
            assert ride['status'] == 'COMPLETED'
            assert ride['dispatchId'] is ride['assignedAt'] is ride['vehicleNo'] is None
            assert view['vehicles'][0]['bay'] == {
                'place': 'S4',
                'purpose': 'CHARGE',
                'status': 'RESERVED',
                'allocatedAt': '2026-12-08T09:00:00Z',
                'enteredAt': None,
            }
        for event, stage in [
            ('OCCUPIED', 'OCCUPIED'),
            ('CHARGE_STARTED', 'CHARGING'),
            ('CHARGE_ENDED', 'ENDED'),
            ('RELEASED', None),
        ]:
            clock.advance(1)
            fms.depot.observe(car.vehicle_id, 'S4', event, event, clock())
            for read in (memory, saved):
                bay = read()['vehicles'][0]['bay']
                if stage is None:
                    assert bay is None
                else:
                    assert bay['status'] == stage
                    assert bay['enteredAt'] == '2026-12-08T09:00:01Z'


def test_other_services_keep_their_persisted_type_and_duration(database) -> None:
    with psycopg.connect(database) as conn:
        conn.execute("""
            INSERT INTO service_requests
                (id, user_id, idempotency_key, service_type, pickup_place_id,
                 destination_place_id, rental_duration_s, received_at, source_channel, status)
            VALUES (101,1,'rent','RENT',1,NULL,1800,now(),'APP','RECEIVED'),
                   (102,2,'cargo','CARGO',2,3,NULL,now(),'APP','RECEIVED')
        """)
    with PgOperations(database) as read:
        cargo, rental = read()['requests']
    assert cargo['serviceType'] == 'CARGO' and cargo['rentalDurationS'] is None
    assert rental['serviceType'] == 'RENT' and rental['rentalDurationS'] == 1800
    assert rental['destination'] is None and rental['pickupEtaS'] is None


def test_ack_does_not_refresh_position_or_claim_vehicle_state(
    database, open_store
) -> None:
    fms, link, clock, car, _ = build_world(open_store())
    link.publish_status()
    clock.advance(2)
    fms.rides.request_ride(1, 'heading', 'S1', 'S2')
    link.pump()
    with PgOperations(database) as saved:
        for read in (MemoryOperations(fms.store), saved):
            view = read()['vehicles'][0]
            assert view['id'] == car.vehicle_id
            assert view['reportedState'] == 'IDLE' and view['status'] == 'TO_PICKUP'
            assert view['positionAt'] == '2026-12-08T09:00:00Z'
            assert view['lastReportAt'] == view['stateSince'] == '2026-12-08T09:00:02Z'
            assert 'epoch' not in view
    link.connect(car.vehicle_no, 'S3')
    with PgOperations(database) as saved:
        for read in (MemoryOperations(fms.store), saved):
            view = read()['vehicles'][0]
            assert (
                view['positionAt']
                is view['reportedState']
                is view['batteryVoltageV']
                is None
            )
