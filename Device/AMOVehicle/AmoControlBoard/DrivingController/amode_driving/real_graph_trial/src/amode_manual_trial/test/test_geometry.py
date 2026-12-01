"""Manual anchoring and whole-footprint boundary regression cases."""

import math

import numpy as np
import pytest
from PIL import Image

from amode_manual_trial.geometry import (
    RoadMask,
    anchor_transform,
    compose_pose,
    scan_points,
    transform_points,
)


def test_anchor_with_nonzero_odom_position_and_rotation():
    initial = [1.3, 0.8, -math.pi / 2]
    odom = [0.4, -0.2, math.pi / 3]
    anchor = anchor_transform(initial, odom)
    assert compose_pose(anchor, odom) == pytest.approx(initial)
    moved = compose_pose(
        anchor, [0.4 + 0.1 * math.cos(odom[2]), -0.2 + 0.1 * math.sin(odom[2]), odom[2]]
    )
    assert moved == pytest.approx([1.3, 0.7, -math.pi / 2])


def test_scan_filters_invalid_ranges_and_applies_sensor_offset():
    result = scan_points(
        [1, math.inf, math.nan, 0.05, 3], 0, math.pi / 2, 0.1, 2.0, [2, 1, math.pi / 2]
    )
    assert result == pytest.approx(np.array([[2, 2]]))
    assert transform_points([], [0, 0, 0]).shape == (0, 2)


def test_footprint_cannot_cross_mask_boundary(tmp_path):
    path = tmp_path / 'mask.png'
    Image.fromarray(np.full((200, 200), 255, dtype=np.uint8)).save(path)
    mask = RoadMask(path, 1, 1)
    assert mask.footprint_clear([[0.5, 0.5, 0]])
    assert not mask.footprint_clear([[0.05, 0.5, 0]])
    assert not mask.footprint_clear([[0.5, 0.04, math.pi / 4]])
    assert not mask.contains([[-0.01, 0.5], [1.01, 0.5], [0.5, -0.01]]).any()


def test_interior_hole_is_checked_not_only_outline(tmp_path):
    path = tmp_path / 'mask.png'
    mask_array = np.full((200, 200), 255, dtype=np.uint8)
    mask_array[98:102, 98:102] = 0
    Image.fromarray(mask_array).save(path)
    mask = RoadMask(path, 1, 1)
    assert not mask.footprint_clear([[0.5, 0.5, 0]])
    assert mask.footprint_clear([[0.75, 0.75, 0]])
