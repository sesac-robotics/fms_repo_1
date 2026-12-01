"""Tests for BNO055 decoding and freeze detection (no hardware needed)."""

import math
import struct

from amode_driving.bno055_driver import FreezeDetector, decode


def block(gyro_z_lsb: int = 0, accel_z_lsb: int = 981) -> bytes:
    values = [0] * 16
    values[2] = accel_z_lsb
    values[8] = gyro_z_lsb
    values[12] = 16384  # quaternion w = 1
    return struct.pack('<16h', *values)


def test_decode_units() -> None:
    s = decode(block(gyro_z_lsb=16 * 90))
    assert math.isclose(s.accel[2], 9.81)
    assert math.isclose(s.gyro[2], math.pi / 2)  # 90 deg/s in rad/s
    assert s.quat_wxyz == (1.0, 0.0, 0.0, 0.0)


def test_freeze_detector_triggers_and_recovers() -> None:
    det = FreezeDetector(limit=3)
    same = block()
    results = [det.update(same) for _ in range(4)]
    assert results == [False, False, False, True]
    assert det.update(block(accel_z_lsb=982)) is False


def test_noise_never_freezes() -> None:
    det = FreezeDetector(limit=3)
    assert not any(det.update(block(accel_z_lsb=980 + i % 2)) for i in range(20))
