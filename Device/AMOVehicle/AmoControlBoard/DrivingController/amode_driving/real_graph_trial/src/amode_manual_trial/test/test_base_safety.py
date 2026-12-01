"""Prove stale commands stop and unsupported motors receive no watchdog writes."""

import math
from types import SimpleNamespace

import pytest

from amode_manual_trial.base_safety import (
    BaseDeadman,
    check_bus_watchdog,
    configure_bus_watchdog,
    inspect_motors,
)


class Packet:
    def __init__(self, models=(1060, 1200)):
        self.models = dict(zip((1, 2), models, strict=True))
        self.watchdogs = {1: 0, 2: 0}
        self.writes = []
        self.fail_read = self.fail_write = False
        self.ignore_write = False
        self.goal = self.present = 0

    def read2ByteTxRx(self, _port, motor_id, address):
        assert address == 0
        return self.models[motor_id], -1 if self.fail_read else 0, 0

    def read1ByteTxRx(self, _port, motor_id, address):
        value = 54 if address == 6 else self.watchdogs[motor_id]
        return value, -1 if self.fail_read else 0, 0

    def read4ByteTxRx(self, _port, _motor_id, address):
        value = self.goal if address == 104 else self.present
        return value, -1 if self.fail_read else 0, 0

    def write1ByteTxRx(self, _port, motor_id, address, value):
        self.writes.append((motor_id, address, value))
        if not self.ignore_write:
            self.watchdogs[motor_id] = value
        return (-1 if self.fail_write else 0), 0


def driver(packet):
    return SimpleNamespace(DXL_IDS=[1, 2], packetHandler=packet, portHandler=object())


def test_deadman_expires_even_when_feedback_and_ros_callbacks_still_run():
    core = BaseDeadman()
    assert core.receive((0.04, 0.0, 0.0, 0.0, 0.0, 0.2), 10.0)
    assert core.reason(10.2) == 'ready'
    assert core.reason(10.26) == 'command_expired'
    assert core.reason(11.0) == 'command_expired'


@pytest.mark.parametrize(
    'values',
    [
        (-0.001, 0, 0, 0, 0, 0),
        (0.051, 0, 0, 0, 0, 0),
        (0.04, 0, 0, 0, 0, 0.601),
        (0.04, 0.001, 0, 0, 0, 0),
        (math.nan, 0, 0, 0, 0, 0),
        (0.04, 0, 0, 0, math.inf, 0),
    ],
)
def test_invalid_command_immediately_revokes_previous_velocity(values):
    core = BaseDeadman()
    assert core.receive((0.04, 0, 0, 0, 0, 0.2), 10.0)
    assert not core.receive(values, 10.01)
    assert core.reason(10.01) == 'invalid_command'


def test_write_failure_latches_and_fresh_commands_cannot_rearm_it():
    core = BaseDeadman()
    core.fail('motor_command_write_failed')
    assert not core.receive((0.04, 0, 0, 0, 0, 0), 10.0)
    assert core.reason(10.0) == 'motor_command_write_failed'


def test_inspect_is_read_only_and_configuration_verifies_known_models():
    packet = Packet()
    reports = inspect_motors(driver(packet))
    assert [m['model'] for m in reports] == [1060, 1200]
    assert not packet.writes
    configured = configure_bus_watchdog(driver(packet))
    assert packet.writes == [(1, 98, 0), (1, 98, 15), (2, 98, 0), (2, 98, 15)]
    assert all(m['watchdog_ticks'] == 15 for m in configured)
    assert check_bus_watchdog(driver(packet))


def test_unknown_second_motor_prevents_writes_to_both_motors():
    packet = Packet(models=(1060, 9999))
    with pytest.raises(RuntimeError, match='Unsupported'):
        configure_bus_watchdog(driver(packet))
    assert not packet.writes


@pytest.mark.parametrize('fault', ['fail_read', 'fail_write', 'ignore_write'])
def test_configuration_failures_cannot_report_armed(fault):
    packet = Packet()
    setattr(packet, fault, True)
    with pytest.raises(RuntimeError):
        configure_bus_watchdog(driver(packet))
    if fault == 'fail_read':
        assert not packet.writes


def test_expired_hardware_watchdog_is_detected_without_clearing_it():
    packet = Packet()
    configure_bus_watchdog(driver(packet))
    previous = list(packet.writes)
    packet.watchdogs[1] = 255
    assert not check_bus_watchdog(driver(packet))
    assert packet.writes == previous
    assert packet.watchdogs[1] == 255


@pytest.mark.parametrize('register', ['goal', 'present'])
def test_arming_cannot_clear_a_watchdog_with_nonzero_motion_state(register):
    packet = Packet()
    setattr(packet, register, 10)
    with pytest.raises(RuntimeError, match='Stop and zero'):
        configure_bus_watchdog(driver(packet))
    assert not packet.writes
