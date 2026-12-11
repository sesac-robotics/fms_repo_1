"""Run the separate demo package on the selected local Google Play AVD only."""

import os
import re
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

APP = Path('UI/UserMobile/AndroidApp')
PACKAGE = 'com.amo.passenger.demo'
ACTIVITY = f'{PACKAGE}/com.amo.passenger.MainActivity'


def _run(*args: str | Path, timeout: int = 12) -> str:
    return subprocess.check_output(args, text=True, timeout=timeout).strip()


def _serial(adb: Path, name: str) -> str | None:
    for row in _run(adb, 'devices').splitlines():
        if row.startswith('emulator-') and row.endswith('\tdevice'):
            serial = row.split()[0]
            if _run(adb, '-s', serial, 'emu', 'avd', 'name').splitlines()[0] == name:
                return serial
    return None


def _boot(sdk: Path, name: str) -> str:
    adb = sdk / 'platform-tools/adb'
    emulator = sdk / 'emulator/emulator'
    if name not in _run(emulator, '-list-avds').splitlines():
        raise RuntimeError(
            f'Select an existing Google Play emulator with AMO_DEMO_AVD. Missing {name}'
        )
    running = subprocess.run(
        [
            'pgrep',
            '-f',
            rf'^.*/(emulator|qemu-system-[^ ]+) .*[-]avd {re.escape(name)}( |$)',
        ],
        stdout=subprocess.DEVNULL,
        check=False,
    )
    if running.returncode == 1 and not _serial(adb, name):
        with Path('build/live-emulator.log').open('w') as log:
            subprocess.Popen(
                [emulator, '-avd', name],
                env=dict(os.environ, QT_QPA_PLATFORM='xcb'),
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
            )
    for _ in range(180):
        serial = _serial(adb, name)
        if (
            serial
            and _run(adb, '-s', serial, 'shell', 'getprop', 'sys.boot_completed') == '1'
        ):
            if not _run(
                adb, '-s', serial, 'shell', 'pm', 'path', 'com.google.android.gms'
            ):
                raise RuntimeError(
                    'Google Play services are missing from the selected AVD.'
                )
            return serial
        time.sleep(1)
    raise RuntimeError('Emulator boot timed out. Check build/live-emulator.log.')


def prepare() -> tuple[Path, str, str]:
    """Boot or reuse the selected AVD and install only the verified demo APK."""
    sdk = Path(os.environ['ANDROID_HOME'])
    name = os.environ['AMO_DEMO_AVD']
    print(f'Opening {name} and preparing AMO Demo…')
    serial = _boot(sdk, name)
    device = (sdk / 'platform-tools/adb', '-s', serial)
    subprocess.run(
        [
            './gradlew',
            '-q',
            '--console=plain',
            '--max-workers=3',
            '-PamoLive=true',
            ':app:assembleDebug',
        ],
        cwd=APP,
        check=True,
    )
    apk = APP / 'app/build/live/outputs/apk/debug/app-debug.apk'
    aapt = sdk / 'build-tools/36.0.0/aapt'
    if not _run(aapt, 'dump', 'badging', apk).startswith(f"package: name='{PACKAGE}' "):
        raise RuntimeError('Refusing to replace the classroom app.')
    _run(*device, 'install', '-r', apk, timeout=90)
    return device


@contextmanager
def passenger(device: tuple[Path, str, str], port: int) -> Iterator[None]:
    """Own a fresh reverse tunnel until the demo closes. Leave the AVD running."""
    remote = int(_run(*device, 'reverse', 'tcp:0', f'tcp:{port}'))
    try:
        if not 1024 <= remote <= 65535:
            raise RuntimeError('Invalid emulator tunnel port')
        output = _run(
            *device,
            'shell',
            'am',
            'start',
            '-W',
            '-n',
            ACTIVITY,
            '--ei',
            'demoPort',
            str(remote),
            timeout=30,
        )
        if 'Status: ok' not in output:
            raise RuntimeError('Android could not open AMO Demo.')
        yield
    finally:
        for args in [
            ('shell', 'am', 'force-stop', PACKAGE),
            ('reverse', '--remove', f'tcp:{remote}'),
        ]:
            subprocess.run([*device, *args], check=False, timeout=10)
