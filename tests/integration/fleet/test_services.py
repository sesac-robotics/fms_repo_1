"""Follow Android's three bookings through the real gateway, FMS and Admin Web."""

import asyncio
from contextlib import AsyncExitStack, ExitStack
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from admin_web import browser_url
from amo_admin.model import parse
from amo_main_control.runtime import Runtime
from clients import client_ports, staff_call
from live import demo_runtime

BOOKINGS = (
    (
        'ONE_WAY',
        {'pickup': 'S1', 'destination': 'S2'},
        ['WAIT_BOARDING', 'STOPPED_WAIT'],
    ),
    ('RENT', {'pickup': 'S2', 'rentalDurationS': 60}, ['WAIT_BOARDING', 'RETURN_WAIT']),
    (
        'CARGO',
        {'pickup': 'S1', 'destination': 'S2'},
        [
            'TO_CARGO_DEPOT',
            'COUPLE_WAIT',
            'WAIT_HANDOFF',
            'IN_TRANSIT',
            'DELIVERING',
            'TO_DECOUPLE',
            'DECOUPLE_WAIT',
        ],
    ),
)


def test_three_services(tmp_path: Path) -> None:
    """All three clients must observe the same dispatch and service progression."""
    (tmp_path / 'index.html').write_text('demo')
    asyncio.run(_session(tmp_path))


async def _session(assets: Path) -> None:
    with ExitStack() as resources:
        runtime = demo_runtime(resources, 'local staff')
        async with AsyncExitStack() as stack:
            mobile, staff = await client_ports(stack, runtime)
            launch = await browser_url(stack, staff, 'local staff', assets)
            browser = await stack.enter_async_context(
                httpx.AsyncClient(base_url=launch.split('/launch/')[0], trust_env=False)
            )
            link = (await browser.get(launch)).headers['location']
            key = urlsplit(link).fragment.removeprefix('demo=')
            browser.headers['Authorization'] = f'Bearer {key}'
            login = await staff_call(
                staff,
                '/api/auth/login',
                body={'email': 'admin@amo.local', 'password': 'local staff'},
            )
            phone = await stack.enter_async_context(
                httpx.AsyncClient(
                    base_url=f'http://127.0.0.1:{mobile}', trust_env=False
                )
            )
            result = await phone.post(
                '/api/auth/login',
                json={
                    'email': 'passenger1@example.test',
                    'password': 'integration test only',
                },
            )
            phone.headers['Authorization'] = 'Bearer ' + result.json()['token']
            for service, fields, phases in BOOKINGS:
                payload = dict(fields, serviceType=service, idempotencyKey=service)
                booked = (
                    await phone.post('/api/rides', json=payload)
                ).raise_for_status()
                ride = booked.json()['ride']
                assert ride['serviceType'] == service
                if service == 'RENT':
                    assert ride['destination'] is None
                await _follow(
                    runtime, phone, browser, staff, login['token'], ride, phases
                )
            history = (await phone.get('/api/me/trips')).json()['trips']
            assert [r['serviceType'] for r in history] == ['CARGO', 'RENT', 'ONE_WAY']
            assert all(r['status'] == 'COMPLETED' for r in history)


async def _follow(
    runtime: Runtime,
    phone: httpx.AsyncClient,
    browser: httpx.AsyncClient,
    staff: int,
    token: str,
    booking: dict,
    expected: list[str],
) -> None:
    phases = []
    points = set()
    countdown = set()
    distances = []
    checked_targets = set()
    estimates = {'PICKUP': set(), 'DESTINATION': set()}
    for _ in range(300):
        for _ in range(10):
            runtime.simulator.step(0.1)
        trip = (await phone.get('/api/me/trips')).json()['trips'][0]
        phase = trip['servicePhase']
        if trip['vehiclePosition']:
            point = trip['vehiclePosition']
            points.add((point['xM'], point['yM']))
        if trip['rentalRemainingS'] is not None:
            countdown.add(trip['rentalRemainingS'])
        eta, target = trip['arrivalEtaS'], trip['arrivalTarget']
        if eta is not None:
            assert trip['vehiclePosition'] and type(eta) is int and eta > 0
            assert phase in ('TO_PICKUP', 'TO_DEST', 'IN_TRANSIT')
            assert target == ('PICKUP' if phase == 'TO_PICKUP' else 'DESTINATION')
            estimates[target].add(eta)
        else:
            assert target is None
        distance = trip['remainingDistanceMeters']
        if distance is not None:
            assert trip['serviceType'] != 'RENT' and phase in ('TO_DEST', 'IN_TRANSIT')
            assert distance >= 0 and trip['vehiclePosition']
            distances.append(distance)
        if not phases or phases[-1] != phase:
            phases.append(phase)
        elif target is None or target in checked_targets:
            continue
        web = (await browser.get('/api/operations')).json()
        fms = parse(await staff_call(staff, '/api/operations', token))
        current = fms.requests[0]
        row = web['requests'][0]
        assert len(fms.vehicles) == len(web['vehicles']) == 4
        assert str(current.id) == str(row['id']) == trip['id'] == booking['id']
        assert current.service_type == row['serviceType'] == trip['serviceType']
        assert current.service_phase == row['servicePhase'] == phase
        assert current.vehicle_no == row['vehicleNo'] == trip['vehicleNo']
        assert current.arrival_eta_s == row['arrivalEtaS'] == eta
        assert current.arrival_target == row['arrivalTarget'] == target
        if eta is None:
            assert current.arrival_reported_at is row['arrivalReportedAt'] is None
        else:
            checked_targets.add(target)
            sample = datetime.fromisoformat(trip['vehiclePosition']['reportedAt'])
            assert current.arrival_reported_at == sample
            assert datetime.fromisoformat(row['arrivalReportedAt']) == sample
        assert current.destination == row['destination'] == trip['destination']
        if current.service_type == 'RENT' and phase == 'TO_DEST':
            assert current.destination == 'S3'
        assert (
            current.rental_remaining_s
            == row['rentalRemainingS']
            == trip['rentalRemainingS']
        )
        assert current.passenger_name == row['passengerName'] == '김민지'
        if phase == 'COMPLETED':
            assert trip['vehiclePosition'] is None and current.vehicle_no is None
            break
    assert phases[-1] == 'COMPLETED', phases
    assert [phase for phase in phases if phase in expected] == expected
    assert len(points) > 3
    assert checked_targets == estimates.keys()
    assert all(len(values) > 1 for values in estimates.values())
    if booking['serviceType'] == 'RENT':
        assert booking['rentalRemainingS'] is None
        assert len(countdown) > 1 and max(countdown) <= 60
    else:
        assert not countdown
        assert len(distances) > 1 and distances[0] > distances[-1]
