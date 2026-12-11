"""One in-memory Main Control fleet for FMS, Admin Web and Android."""

import argparse
import asyncio
import os
import secrets
import signal
import subprocess
import sys
from contextlib import AsyncExitStack, ExitStack
from pathlib import Path

from admin_web import open_admin
from amo_main_control.adapters.mock.accounts import MemoryAccounts
from amo_main_control.adapters.mock.simulator import Simulator
from amo_main_control.config import Settings
from amo_main_control.runtime import Runtime, build
from clients import client_ports
from emulator import passenger, prepare

UI = Path('UI/MainControllerPC/AMOAdmin')
MAX_CARS = 8


def demo_runtime(stack: ExitStack, staff_password: str, cars: int = 4) -> Runtime:
    """Start 4–8 mock vehicles in the F-17 depot, scoped to the caller’s stack."""
    if not 4 <= cars <= MAX_CARS:
        raise ValueError('Choose 4 to 8 demo cars.')
    settings = Settings(
        simulation=True,
        sim_ride_every_s=0,
        sim_charging_bays=cars,
        dev_password=staff_password,
        jwt_secret=secrets.token_urlsafe(48),
    )
    runtime = build(settings, stack)
    sim = runtime.simulator
    # Publish a battery sample before Main Control evaluates the charging guard.
    sim.step(0)
    sim.step(sim.settings.board_s)
    sim.step(0)
    accounts = runtime.passenger.auth.accounts
    if not isinstance(accounts, MemoryAccounts):
        raise RuntimeError('The demo requires isolated in-memory accounts.')
    accounts.add(
        'passenger1@example.test',
        '김민지',
        'PASSENGER',
        'integration test only',
        profile_user_id=1,
    )
    return runtime


async def dashboard(
    port: int, password: str, browser_pid: int | None
) -> asyncio.subprocess.Process:
    """Open the visible PyQt window without exposing credentials on the command line."""
    env = dict(os.environ, PYTHONPATH=str(UI), QT_QPA_PLATFORM='xcb')
    libs = Path.home() / '.local/share/amo-launchers/lib'
    if libs.is_dir():
        env['LD_LIBRARY_PATH'] = os.pathsep.join(
            filter(None, (str(libs), env.get('LD_LIBRARY_PATH')))
        )
    proc = await asyncio.create_subprocess_exec(
        UI / '.venv/bin/python',
        '-u',
        '-B',
        Path(__file__).with_name('live_window.py'),
        str(port),
        os.environ['AMO_DEMO_AVD'],
        str(browser_pid or 0),
        stdin=asyncio.subprocess.PIPE,
        env=env,
    )
    proc.stdin.write((password + '\n').encode())
    proc.stdin.close()
    return proc


async def drive(sim: Simulator, proc: asyncio.subprocess.Process) -> None:
    """Move only mock cars. Cap elapsed seconds after a laptop suspend or stall."""
    loop = asyncio.get_running_loop()
    start = previous = loop.time()
    waiting_for_ride = True
    while proc.returncode is None:
        await asyncio.sleep(0.05)
        now = loop.time()
        # Run two bounded simulation ticks per real tick, preserving pose timestamps.
        elapsed = min(now - previous, 0.25)
        sim.step(elapsed)
        sim.step(elapsed)
        previous = now
        if waiting_for_ride and now - start > 35:
            if not sim.fms.rides.passenger_trips(1):
                raise RuntimeError(
                    'Android did not submit the first trip. Check AMO Demo and ADB.'
                )
            waiting_for_ride = False
    if proc.returncode:
        raise RuntimeError('FMS closed unexpectedly.')


async def main() -> None:
    """Run until the FMS window closes or the operator presses Ctrl+C."""
    parser = argparse.ArgumentParser(
        prog='./demo', description='Run the local taxi, rental and cargo simulation.'
    )
    parser.add_argument(
        'cars', type=int, choices=range(4, MAX_CARS + 1), nargs='?', default=4
    )
    args = parser.parse_args()
    if not os.environ.get('DISPLAY'):
        raise RuntimeError('Start the demo on a graphical Ubuntu desktop.')
    device = prepare()
    password = secrets.token_urlsafe(24)
    task = asyncio.current_task()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    with ExitStack() as resources:
        runtime = demo_runtime(resources, password, args.cars)
        async with AsyncExitStack() as stack:
            web, staff = await client_ports(stack, runtime)
            browser_pid = await open_admin(stack, staff, password)
            with passenger(device, web):
                proc = await dashboard(staff, password, browser_pid)
                try:
                    print('Close the FMS window or press Ctrl+C to stop.')
                    await drive(runtime.simulator, proc)
                finally:
                    if proc.returncode is None:
                        proc.terminate()
                        await proc.wait()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f'Demo stopped. {error}')
