"""RViz message contracts and raster coordinates without a ROS node."""

import math
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from amode_manual_trial.rviz_io import pose_command, road_preview_data


def message(initial: bool = True, frame: str = 'track_map', stamp: float = 10):
    pose = NS(
        position=NS(x=0.4, y=0.8, z=0.0),
        orientation=NS(x=0.0, y=0.0, z=math.sin(0.3), w=math.cos(0.3)),
    )
    return NS(
        header=NS(
            frame_id=frame, stamp=NS(sec=int(stamp), nanosec=round((stamp % 1) * 1e9))
        ),
        pose=NS(pose=pose) if initial else pose,
    )


def test_initial_pose_retains_heading() -> None:
    command = pose_command(message(), 'initial', 10.1)
    assert command['op'] == 'initial'
    assert command['x'] == 0.4 and command['y'] == 0.8
    assert command['yaw'] == pytest.approx(0.6)


def test_goal_heading_is_automatically_selected_downstream() -> None:
    assert pose_command(message(initial=False), 'goal', 10.1) == {
        'op': 'goal',
        'x': 0.4,
        'y': 0.8,
    }


@pytest.mark.parametrize('frame', ['map', 'odom', '/track_map', ''])
def test_other_frames_are_rejected(frame: str) -> None:
    with pytest.raises(ValueError, match='Fixed Frame'):
        pose_command(message(frame=frame), 'initial', 10.1)


@pytest.mark.parametrize('now', [12.001, 9.749])
def test_stale_and_future_poses_are_rejected(now: float) -> None:
    with pytest.raises(ValueError, match='stale or future'):
        pose_command(message(), 'initial', now)


@pytest.mark.parametrize('value', [math.nan, math.inf, -math.inf])
def test_nonfinite_position_is_rejected(value: float) -> None:
    msg = message()
    msg.pose.pose.position.x = value
    with pytest.raises(ValueError, match='non-finite'):
        pose_command(msg, 'initial', 10.1)


def test_unnormalized_and_tilted_quaternions_are_rejected() -> None:
    msg = message()
    msg.pose.pose.orientation.w = 0.0
    with pytest.raises(ValueError, match='normalized planar'):
        pose_command(msg, 'initial', 10.1)
    msg = message()
    msg.pose.pose.orientation.x = 0.1
    with pytest.raises(ValueError, match='normalized planar'):
        pose_command(msg, 'initial', 10.1)


def test_drawing_bounds_are_enforced() -> None:
    msg = message()
    msg.pose.pose.position.y = 2.3
    with pytest.raises(ValueError, match='drawing extent'):
        pose_command(msg, 'initial', 10.1)


def test_preview_is_uniform_metric_and_bottom_row_first(tmp_path) -> None:
    path = tmp_path / 'mask.png'
    image = Image.new('L', (2, 2))
    image.putdata([255, 0, 0, 255])
    image.save(path)
    width, height, resolution, data = road_preview_data(path)
    assert (width, height, resolution) == (488, 445, 0.005)
    assert width * resolution == pytest.approx(2.440)
    assert height * resolution == pytest.approx(2.225)
    assert len(data) == width * height
    assert data[0] == 100 and data[width - 1] == 0
    assert data[-width] == 0 and data[-1] == 100
