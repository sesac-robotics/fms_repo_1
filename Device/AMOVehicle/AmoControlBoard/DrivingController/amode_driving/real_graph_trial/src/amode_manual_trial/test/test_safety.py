"""Exercise permission loss and malformed input independently of ROS."""

import math

import pytest

from amode_manual_trial.safety import GuardCore, Velocity, supported_velocity


def ready(now: float = 10.0) -> GuardCore:
    core = GuardCore(motion_enabled=True)
    core.publishers(True)
    core.heartbeat(True, now)
    core.scan(True, now)
    core.odom(True, now)
    core.command(Velocity(0.04, 0.2), now)
    return core


def test_default_cannot_arm_itself() -> None:
    core = GuardCore()
    core.publishers(True)
    core.heartbeat(True, 1.0)
    core.scan(True, 1.0)
    core.odom(True, 1.0)
    core.command(Velocity(0.04, 0.2), 1.0)
    decision = core.evaluate(1.0)
    assert not decision.allowed
    assert decision.command == Velocity()


@pytest.mark.parametrize('missing', ['heartbeat', 'scan', 'odom', 'command'])
def test_one_expired_input_stops_despite_other_live_inputs(missing: str) -> None:
    core = ready()
    future = 10.51 if missing == 'scan' else 10.31
    for name in ('heartbeat', 'scan', 'odom', 'command'):
        if name != missing:
            value = Velocity(0.04, 0.2) if name == 'command' else True
            getattr(core, name)(value, future)
    for now in (future, future + 0.05):
        decision = core.evaluate(now)
        assert not decision.allowed
        assert decision.command == Velocity()
        assert decision.reason == f'{missing}_stale'


@pytest.mark.parametrize(
    'bad',
    [
        None,
        Velocity(-0.001, 0.0),
        Velocity(math.nan, 0.0),
        Velocity(0.02, math.inf),
        Velocity(0.101, 0.0),
        Velocity(0.0, -1.201),
    ],
)
def test_bad_command_revokes_a_previously_valid_command(bad: Velocity | None) -> None:
    core = ready()
    assert core.evaluate(10.0).allowed
    core.command(bad, 10.01)
    assert core.evaluate(10.01).reason == 'command_invalid'
    assert core.evaluate(10.02).command == Velocity()
    core.command(Velocity(0.03, -0.2), 10.03)
    assert core.evaluate(10.03).command == Velocity(0.03, -0.2)


def test_valid_finite_command_saturates_without_allowing_reverse() -> None:
    core = ready()
    core.command(Velocity(0.08, -0.9), 10.01)
    decision = core.evaluate(10.01)
    assert decision.allowed
    assert decision.command == Velocity(0.05, -0.6)


def test_explicit_stop_and_publisher_conflict_override_fresh_commands() -> None:
    core = ready()
    core.heartbeat(False, 10.01)
    assert core.evaluate(10.01).command == Velocity()
    core.heartbeat(True, 10.02)
    core.publishers(False)
    assert core.evaluate(10.02).reason == 'output_publisher_conflict'
    assert core.evaluate(10.02).command == Velocity()


@pytest.mark.parametrize('sensor', ['scan', 'odom'])
def test_new_but_invalid_sensor_does_not_keep_motion_alive(sensor: str) -> None:
    core = ready()
    getattr(core, sensor)(False, 10.01)
    decision = core.evaluate(10.01)
    assert decision.reason == f'{sensor}_invalid'
    assert decision.command == Velocity()


def test_backward_or_nonfinite_clock_fails_closed() -> None:
    core = ready()
    assert not core.evaluate(9.99).allowed
    assert not core.evaluate(math.nan).allowed
    core.command(Velocity(0.04, 0.2), math.inf)
    assert not core.evaluate(10.01).allowed


def test_configuration_cannot_relax_trial_speed_or_freshness_limits() -> None:
    with pytest.raises(ValueError):
        GuardCore(max_linear=0.1)
    with pytest.raises(ValueError):
        GuardCore(scan_timeout=0.6)


@pytest.mark.parametrize('component', range(6))
def test_malformed_full_twist_is_never_partially_forwarded(component: int) -> None:
    values = [0.02, 0.0, 0.0, 0.0, 0.0, 0.1]
    values[component] = math.nan
    assert supported_velocity(tuple(values)) is None


@pytest.mark.parametrize('component', [1, 2, 3, 4])
def test_unsupported_full_twist_axis_is_rejected(component: int) -> None:
    values = [0.02, 0.0, 0.0, 0.0, 0.0, 0.1]
    values[component] = 0.001
    assert supported_velocity(tuple(values)) is None
