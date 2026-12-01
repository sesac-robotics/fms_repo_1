"""BNO055 IMU access without a soft reset, plus ROS-free sample decoding."""

import math
import struct
import time
from dataclasses import dataclass
from typing import Protocol

ADDR = 0x28
REG_CHIP_ID, REG_PAGE, REG_DATA = 0x00, 0x07, 0x08
REG_STATUS, REG_ERR, REG_UNIT, REG_MODE, REG_PWR = 0x39, 0x3A, 0x3B, 0x3D, 0x3E
CHIP_ID = 0xA0
MODE_CONFIG, MODE_IMU = 0x00, 0x08  # IMU mode fuses accel and gyro, no magnetometer.
STATUS_FUSION_RUNNING = 0x05
DATA_LEN = 32  # accel, mag, gyro, euler and quaternion registers
DEG_TO_RAD = math.pi / 180.0


@dataclass(frozen=True)
class ImuSample:
    """Decoded sample in SI units: m/s^2, rad/s and a unit quaternion."""

    accel: tuple[float, float, float]
    gyro: tuple[float, float, float]
    quat_wxyz: tuple[float, float, float, float]


def decode(raw: bytes) -> ImuSample:
    """Decode the 32-byte block read from REG_DATA (UNIT_SEL = 0x00)."""
    v = struct.unpack('<16h', raw)
    accel = (v[0] / 100.0, v[1] / 100.0, v[2] / 100.0)
    # The chip reports deg/s at 16 LSB per unit; ROS expects rad/s.
    gyro = (
        v[6] / 16.0 * DEG_TO_RAD,
        v[7] / 16.0 * DEG_TO_RAD,
        v[8] / 16.0 * DEG_TO_RAD,
    )
    quat = (v[12] / 16384.0, v[13] / 16384.0, v[14] / 16384.0, v[15] / 16384.0)
    return ImuSample(accel, gyro, quat)


class FreezeDetector:
    """Flag a frozen chip when identical raw blocks repeat.

    A live sensor never repeats the full block because accelerometer noise
    changes the low bits even while the robot is stationary.
    """

    def __init__(self, limit: int = 10) -> None:
        self.limit = limit
        self.previous: bytes | None = None
        self.repeats = 0

    def update(self, raw: bytes) -> bool:
        """Return True while the last `limit` blocks were identical."""
        self.repeats = self.repeats + 1 if raw == self.previous else 0
        self.previous = raw
        return self.repeats >= self.limit


class SmbusLike(Protocol):
    def read_byte_data(self, addr: int, reg: int) -> int: ...
    def write_byte_data(self, addr: int, reg: int, val: int) -> None: ...
    def read_i2c_block_data(self, addr: int, reg: int, n: int) -> list[int]: ...


class Bno055:
    """Configure and read the chip. Never writes the reset bit in SYS_TRIGGER.

    The vendor driver soft-resets the chip at start-up, after which the chip
    stops answering on I2C until power is removed.
    """

    def __init__(self, bus: SmbusLike) -> None:
        self.bus = bus

    def _write(self, reg: int, val: int) -> None:
        self.bus.write_byte_data(ADDR, reg, val)
        time.sleep(0.01)

    def configure(self, timeout_s: float = 1.0) -> None:
        """Enter IMU mode and wait for fusion; raise OSError on failure."""
        chip = self.bus.read_byte_data(ADDR, REG_CHIP_ID)
        if chip != CHIP_ID:
            raise OSError(f'unexpected chip id 0x{chip:02x}')
        self._write(REG_MODE, MODE_CONFIG)
        time.sleep(0.03)
        self._write(REG_PAGE, 0x00)
        self._write(REG_PWR, 0x00)  # normal power
        self._write(REG_UNIT, 0x00)  # m/s^2, deg/s, degrees
        self._write(REG_MODE, MODE_IMU)
        time.sleep(0.03)
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.bus.read_byte_data(ADDR, REG_STATUS) == STATUS_FUSION_RUNNING:
                return
            time.sleep(0.05)
        status = self.bus.read_byte_data(ADDR, REG_STATUS)
        error = self.bus.read_byte_data(ADDR, REG_ERR)
        raise OSError(f'status 0x{status:02x}, error 0x{error:02x}')

    def read_raw(self) -> bytes:
        return bytes(self.bus.read_i2c_block_data(ADDR, REG_DATA, DATA_LEN))
