"""One deterministic taxi workflow, using only disposable services and simulated devices."""

import asyncio
import secrets
from contextlib import AsyncExitStack, ExitStack
from datetime import UTC, datetime, timedelta

import psycopg
from amo_admin.model import parse
from amo_main_control.adapters.db.signals import SignalRecords
from amo_main_control.adapters.db.store import PgStore
from amo_main_control.adapters.mock.trips import LaneRoutes, load_graph
from amo_main_control.adapters.ros.signals import SignalLink
from amo_main_control.adapters.ros.vehicle_link import RosVehicleLink
from amo_main_control.application.fms import Fms
from amo_main_control.config import Settings
from amo_main_control.runtime import build
from cars import Car, register
from clients import android, capture_fms, listeners, staff_call
from equipment import check_board, check_depot
from passenger import report_check
from pg_server import PgServer
from seed import SETTINGS, seed
from transport import Network


async def _ride(net: Network, fms: Fms, car: Car, vision: int, key: str) -> None:
    (request,) = fms.store.requests.values()
    vehicle = car.taxi.vehicle
    assert fms.store.open_dispatch_of_request(request.id).vehicle_id == vehicle
    print(
        f'2  Kotlin booked S1 → S2. Request {request.id} assigned to {fms.store.vehicles[vehicle].vehicle_no}.'
    )

    async def execute(target: str, state: str):
        await net.until(lambda: bool(car.queue), target)
        ident = await asyncio.to_thread(car.execute, target)
        await net.until(
            lambda: fms.store.commands[ident].status == 'COMPLETED'
            and fms.store.vehicles[vehicle].state == state
            and (
                target.startswith('WAIT')
                or target == 'STOPPED_WAIT'
                or any(
                    e.command_id == ident
                    and e.type == 'ARRIVED'
                    and e.result_code == 'APPLIED'
                    for e in fms.store.events
                )
            ),
            target + ' completion',
        )

    async def observe(kind: str):
        now = datetime.now(UTC)
        evidence = dict(
            vehicle_id=vehicle,
            trip_id=request.id,
            user_id=1,
            frame='frame-' + kind,
            observed=now,
            checked=now,
            check=kind,
            result='CONFIRMED',
            result_key='test-' + kind,
        )
        for _ in range(2):
            await asyncio.to_thread(report_check, vision, key, **evidence)

    await execute('S1', 'TO_PICKUP')
    await execute('WAIT_BOARDING', 'WAIT_BOARDING')
    await observe('BOARDING')
    assert request.status == 'IN_PROGRESS'
    print('3  Pickup confirmed. Simulated Vision reported boarding over HTTP.')
    await execute('S2', 'TO_DEST')
    await execute('STOPPED_WAIT', 'STOPPED_WAIT')
    await observe('ALIGHTING')
    assert request.status == 'COMPLETED'
    print('4  Drop-off confirmed. Duplicate observations produced no extra commands.')
    await execute('DEPOT', 'TO_DEPOT')
    assert len(fms.store.commands) == 5
    await check_depot(net, fms, car)
    print(
        '5  Depot confirmed occupancy, charging, charger stop and bay release. Car is IDLE.'
    )


async def run() -> None:
    """Run with the shell launcher. Never accept an external DSN or device address."""
    if not __debug__:
        raise RuntimeError('Run with assertions enabled')
    with ExitStack() as stack:
        pg = PgServer()
        stack.callback(pg.stop)
        graph = load_graph()
        dsn = pg.new_database()
        seed(dsn, graph)
        store = PgStore(dsn, graph.version)
        stack.callback(store.close)
        conn = stack.enter_context(psycopg.connect(dsn, autocommit=True))
        net = Network(stack)

        def now():
            return datetime.now(UTC)

        link = RosVehicleLink(net.controls, now, timedelta(seconds=5))
        fms = Fms(link, LaneRoutes(graph, 0.1), now, settings=SETTINGS, store=store)
        for i in range(1, 5):
            fms.add_vehicle(f'TEST-{i:02}')
        link.attach(fms)
        board = SignalLink(net.signal_control, 1, SignalRecords(conn))
        net.start(stack)
        cars = await register(net, graph)
        await net.until(
            lambda: all(v.battery.percent for v in store.vehicles.values()), 'telemetry'
        )
        print(f'1  Four simulated taxis registered on {graph.map_id} {graph.version}.')
        settings = Settings(
            db_dsn=dsn,
            jwt_secret=secrets.token_hex(32),
            vision_key=secrets.token_hex(32),
        )
        runtime = build(settings, stack, fleet=fms)
        async with AsyncExitStack() as web:
            port, vision, staff = await listeners(
                web, runtime, board, settings.vision_key
            )
            login = await staff_call(
                staff,
                '/api/auth/login',
                body={
                    'email': 'staff@example.test',
                    'password': 'integration test only',
                },
            )
            token = login['token']
            async with android(port) as client:
                await net.until(
                    lambda: client.returncode is not None or any(c.queue for c in cars),
                    'Kotlin booking',
                    100,
                )
                assert client.returncode is None, 'Kotlin exited before dispatch'
                (car,) = [c for c in cars if c.queue]
                await _ride(net, fms, car, vision, settings.vision_key)
            await check_board(net, board, staff, token)
            snapshot = parse(
                await staff_call(staff, '/api/operations', token), received_at=now()
            )
            (trip,) = snapshot.requests
            assert len(snapshot.vehicles) == 4 and all(
                v.status == 'IDLE' for v in snapshot.vehicles
            )
            assert trip.id == next(iter(store.requests)) and trip.status == 'COMPLETED'
            assert snapshot.signals[0].phase == 'ALL_RED'
            await capture_fms(staff, trip.id)
            assert conn.execute('SELECT count(*) FROM dispatches').fetchone() == (1,)
            assert (
                conn.execute("""SELECT count(*) FROM facility_uses
                WHERE entered_at IS NOT NULL AND released_at IS NOT NULL""").fetchone()
                == (1,)
            )
            assert conn.execute(
                'SELECT delivered_at IS NOT NULL FROM signal_commands'
            ).fetchone() == (True,)
            print(
                f'6  SignalKit acknowledged ALL_RED. Kotlin and FMS both show request {trip.id} COMPLETED.'
            )
    print('PASS  Test database removed. No physical motion.')


if __name__ == '__main__':
    asyncio.run(run())
