"""Command expiry and explicitly supported DYNAMIXEL RAM watchdog configuration.

ROBOTIS control tables: XL430-W250 model 1060 and XL330-M288 model 1200.
https://emanual.robotis.com/docs/en/dxl/x/xl430-w250/#bus-watchdog98
https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/#bus-watchdog98
All instruction packets feed the hardware watchdog, including feedback reads.
"""

import math
from typing import Any

from .safety import supported_velocity

SUPPORTED_MODELS = {1060: 'XL430-W250', 1200: 'XL330-M288'}
WATCHDOG_ADDRESS = 98


class BaseDeadman:
    """Keep command validity separate from odometry and ROS executor health."""

    def __init__(self, timeout: float = 0.25) -> None:
        if not math.isfinite(timeout) or not 0 < timeout <= 0.3:
            raise ValueError('Base command timeout must be within 0.3 seconds')
        self.timeout = timeout
        self.last: float | None = None
        self.valid = False
        self.failure = ''

    def receive(
        self, components: tuple[float, float, float, float, float, float], now: float
    ) -> bool:
        velocity = supported_velocity(components)
        self.valid = (
            not self.failure
            and math.isfinite(now)
            and velocity is not None
            and 0 <= velocity.linear_x <= 0.05
            and abs(velocity.angular_z) <= 0.6
        )
        self.last = now if math.isfinite(now) else None
        return self.valid

    def fail(self, reason: str) -> None:
        self.failure = self.failure or reason
        self.valid = False

    def reason(self, now: float) -> str:
        if self.failure:
            return self.failure
        if not math.isfinite(now):
            return 'invalid_clock'
        if self.last is None or not 0 <= now - self.last <= self.timeout:
            return 'command_expired'
        return 'ready' if self.valid else 'invalid_command'


def _read(driver: Any, motor_id: int, address: int, size: int = 1) -> int:
    method = getattr(driver.packetHandler, f'read{size}ByteTxRx')
    value, comm, error = method(driver.portHandler, motor_id, address)
    if comm != 0 or error != 0:
        raise RuntimeError(f'Motor {motor_id} read {address} failed: {comm}/{error}')
    return int(value)


def inspect_motors(driver: Any) -> list[dict[str, int]]:
    """Read model and firmware without changing any motor register."""
    ids = tuple(driver.DXL_IDS)
    if len(ids) != 2 or len(set(ids)) != 2:
        raise ValueError('Exactly two distinct wheel motor IDs are required')
    return [
        {'id': i, 'model': _read(driver, i, 0, 2), 'firmware': _read(driver, i, 6)}
        for i in ids
    ]


def configure_bus_watchdog(driver: Any, ticks: int = 15) -> list[dict[str, int]]:
    """Arm only recognized models, verify both stages, never alter EEPROM."""
    if isinstance(ticks, bool) or not isinstance(ticks, int) or not 1 <= ticks <= 15:
        raise ValueError('Hardware watchdog must be between 20 and 300 ms')
    motors = inspect_motors(driver)
    if any(m['model'] not in SUPPORTED_MODELS for m in motors):
        raise RuntimeError(f'Unsupported watchdog motor model(s): {motors}')
    for motor in motors:
        goal = _read(driver, motor['id'], 104, 4)
        present = _read(driver, motor['id'], 128, 4)
        present = present - 2**32 if present >= 2**31 else present
        if goal != 0 or abs(present) > 2:
            raise RuntimeError('Stop and zero both motors before arming the watchdog')
        value = _read(driver, motor['id'], WATCHDOG_ADDRESS)
        if value not in (*range(128), 255):
            raise RuntimeError('Unexpected hardware watchdog register value')
    for motor in motors:
        for value in (0, ticks):
            comm, error = driver.packetHandler.write1ByteTxRx(
                driver.portHandler, motor['id'], WATCHDOG_ADDRESS, value
            )
            if comm != 0 or error != 0:
                raise RuntimeError(f'Motor {motor["id"]} watchdog write failed')
            if _read(driver, motor['id'], WATCHDOG_ADDRESS) != value:
                raise RuntimeError(f'Motor {motor["id"]} watchdog verification failed')
        motor['watchdog_ticks'] = ticks
    return motors


def check_bus_watchdog(driver: Any, ticks: int = 15) -> bool:
    """Detect an expired or changed watchdog without clearing its error latch."""
    return all(_read(driver, i, WATCHDOG_ADDRESS) == ticks for i in driver.DXL_IDS)
