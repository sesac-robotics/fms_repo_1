"""Check acquisition-time TF queuing without ROS nodes or permissive TF fallback."""

from types import SimpleNamespace

import numpy as np
import pytest
from builtin_interfaces.msg import Time as Stamp
from geometry_msgs.msg import TransformStamped
from sensor_msgs.msg import LaserScan

from amode_manual_trial import scan_projector


def scan(seconds: float) -> LaserScan:
    nanoseconds = round(seconds * 1e9)
    message = LaserScan()
    message.header.frame_id = 'laser'
    message.header.stamp = Stamp(sec=nanoseconds // 10**9, nanosec=nanoseconds % 10**9)
    message.angle_min, message.angle_increment = 0.0, 0.1
    message.range_min, message.range_max = 0.05, 5.0
    message.ranges = [1.0]
    return message


class Buffer:
    def __init__(self) -> None:
        self.available: set[int] = set()
        self.calls: list[tuple[str, str, int]] = []

    def lookup_transform(self, target: str, source: str, when):
        self.calls.append((target, source, when.nanoseconds))
        assert when.nanoseconds != 0, 'Latest-time TF fallback is not permitted'
        if when.nanoseconds not in self.available:
            raise RuntimeError('Requested scan-time transform is still in the future')
        message = TransformStamped()
        message.transform.rotation.w = 1.0
        return message


@pytest.fixture
def projector(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    clock = {'ros': 100.0, 'steady': 10.0}
    monkeypatch.setattr(
        scan_projector,
        'time',
        SimpleNamespace(monotonic=lambda: clock['steady']),
    )
    node_clock = SimpleNamespace(
        now=lambda: SimpleNamespace(nanoseconds=round(clock['ros'] * 1e9))
    )
    node = SimpleNamespace(get_clock=lambda: node_clock)
    buffer = Buffer()
    return SimpleNamespace(
        value=scan_projector.ScanProjector(node, buffer), clock=clock, buffer=buffer
    )


def advance(projector, elapsed: float) -> None:
    projector.clock.update(ros=100.0 + elapsed, steady=10.0 + elapsed)


def test_future_transform_is_retried_at_exact_stamp_without_a_new_scan(projector):
    value, buffer = projector.value, projector.buffer
    message = scan(100.0)
    value.push(message)
    points, error = value.update(np.zeros(3))
    assert error and len(points) == 0
    advance(projector, 0.03)
    buffer.available.add(100_000_000_000)
    points, error = value.update(np.array([1.0, 2.0, np.pi / 2]))
    assert not error
    np.testing.assert_allclose(points, [[1.0, 3.0]])
    assert buffer.calls == [('odom', 'laser', 100_000_000_000)] * 2


def test_newest_future_scan_does_not_hide_an_older_transformable_scan(projector):
    value, buffer = projector.value, projector.buffer
    value.push(scan(100.0))
    value.push(scan(100.1))
    advance(projector, 0.1)
    buffer.available.add(100_000_000_000)
    points, error = value.update(np.zeros(3))
    assert not error
    np.testing.assert_allclose(points, [[1.0, 0.0]])
    assert [call[2] for call in buffer.calls] == [100_100_000_000, 100_000_000_000]
    buffer.available.add(100_100_000_000)
    _, error = value.update(np.zeros(3))
    assert not error and buffer.calls[-1][2] == 100_100_000_000


def test_cached_scan_freshness_never_restarts_when_new_transforms_fail(projector):
    value, buffer = projector.value, projector.buffer
    value.push(scan(100.0))
    advance(projector, 0.2)
    buffer.available.add(100_000_000_000)
    _, error = value.update(np.zeros(3))
    assert not error
    buffer.available.clear()
    for elapsed in (0.3, 0.49):
        advance(projector, elapsed)
        value.push(scan(100.0 + elapsed))
        points, error = value.update(np.zeros(3))
        assert not error
        np.testing.assert_allclose(points, [[1.0, 0.0]])
    advance(projector, 0.51)
    value.push(scan(100.51))
    _, error = value.update(np.zeros(3))
    assert error, 'A scan acquired over 0.5 s ago must stop navigation'


def test_reset_discards_cached_points_from_the_previous_manual_anchor(projector):
    value, buffer = projector.value, projector.buffer
    value.push(scan(100.0))
    buffer.available.add(100_000_000_000)
    points, error = value.update(np.zeros(3))
    assert not error
    np.testing.assert_allclose(points, [[1.0, 0.0]])
    value.reset()
    advance(projector, 0.1)
    value.push(scan(100.1))
    points, error = value.update(np.array([3.0, 4.0, 0.0]))
    assert error and len(points) == 0
    buffer.available.add(100_100_000_000)
    points, error = value.update(np.array([3.0, 4.0, 0.0]))
    assert not error
    np.testing.assert_allclose(points, [[4.0, 4.0]])
