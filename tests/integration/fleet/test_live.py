"""Check the live ride path without requiring a desktop, emulator, database or ROS."""

import asyncio
from contextlib import AsyncExitStack, ExitStack
from unittest.mock import patch

import httpx
from amode_map.f17 import MAP_ID, VERSION
from clients import client_ports, staff_call
from live import demo_runtime


def test_isolated_live_trip() -> None:
    """The two real client ports agree and simulated positions change before arrival."""
    with patch.dict('os.environ', AMO_DB_DSN='must never be read', AMO_SIMULATION='0'):
        asyncio.run(_trip())


async def _trip() -> None:
    with ExitStack() as resources:
        runtime = demo_runtime(resources, 'temporary staff')
        async with AsyncExitStack() as stack:
            web, staff = await client_ports(stack, runtime)
            login = await staff_call(
                staff,
                '/api/auth/login',
                body={'email': 'admin@amo.local', 'password': 'temporary staff'},
            )
            client = await stack.enter_async_context(
                httpx.AsyncClient(base_url=f'http://127.0.0.1:{web}', trust_env=False)
            )
            response = await client.post(
                '/api/auth/login',
                json={
                    'email': 'passenger1@example.test',
                    'password': 'integration test only',
                },
            )
            client.headers['Authorization'] = 'Bearer ' + response.json()['token']
            assert (await client.get('/api/me/trips')).json()['trips'] == []
            response = await client.post(
                '/api/rides',
                json={'pickup': 'S1', 'destination': 'S2', 'idempotencyKey': 'live'},
            )
            ride = response.json()['ride']
            assert ride['status'] == 'ASSIGNED'
            assert ride['vehiclePosition'] is None  # No sample for this assignment yet.
            points = []
            for _ in range(2):
                runtime.simulator.step(0.1)
                view = await staff_call(staff, '/api/operations', login['token'])
                # Demo history records each position observed by Admin Web.
                await staff_call(staff, '/api/browser/operations', login['token'])
                assert len(view['vehicles']) == 4
                car = next(
                    v for v in view['vehicles'] if v['vehicleNo'] == ride['vehicleNo']
                )
                (request,) = view['requests']
                assert request['passengerName'] == '김민지'
                assert request['vehicleNo'] == car['vehicleNo']
                (trip,) = (await client.get('/api/me/trips')).json()['trips']
                position = trip['vehiclePosition']
                assert position['mapId'] == MAP_ID
                assert position['mapVersion'] == VERSION
                assert position['reportedAt'].endswith('Z')
                assert (position['xM'], position['yM']) == (car['xM'], car['yM'])
                assert 'passengerName' not in trip
                points.append({'xM': position['xM'], 'yM': position['yM']})
            assert points[0] != points[1]
            for _ in range(1200):
                runtime.simulator.step(0.1)
                if runtime.fleet.rides.passenger_trips(1)[0].status == 'COMPLETED':
                    break
            view = await staff_call(staff, '/api/operations', login['token'])
            (trip,) = (await client.get('/api/me/trips')).json()['trips']
            (request,) = view['requests']
            assert str(request['id']) == trip['id'] == ride['id']
            assert request['status'] == trip['status'] == 'COMPLETED'
            assert request['vehicleNo'] is trip['vehicleNo'] is None
            assert trip['vehiclePosition'] is None
            assert any(e['requestId'] == request['id'] for e in view['events'])
            replay = await staff_call(
                staff, f'/api/operations/requests/{ride["id"]}/route', login['token']
            )
            assert replay['requestId'] == request['id']
            assert replay['frameId'] == MAP_ID
            assert replay['mapVersion'] == VERSION
            assert replay['segments'] == [points]
    with ExitStack() as resources:
        assert (
            demo_runtime(resources, 'new session').fleet.rides.passenger_trips(1) == []
        )
