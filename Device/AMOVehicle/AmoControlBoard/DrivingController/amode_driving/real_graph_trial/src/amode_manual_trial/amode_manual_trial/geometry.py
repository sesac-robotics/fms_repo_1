"""Planar manual anchoring, scan projection and conservative geometry checks."""

import math
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, map_coordinates
from scipy.spatial import cKDTree


def _pose(value: np.ndarray) -> np.ndarray:
    result = np.asarray(value, dtype=float)
    if result.shape != (3,) or not np.isfinite(result).all():
        raise ValueError('A finite x/y/yaw pose is required')
    return result


def _points(value: np.ndarray) -> np.ndarray:
    result = np.asarray(value, dtype=float)
    if result.size == 0:
        return np.empty((0, 2))
    if result.ndim != 2 or result.shape[1] != 2:
        raise ValueError('Points must have shape N x 2')
    if not np.isfinite(result).all():
        raise ValueError('Points must be finite')
    return result


def transform_points(points: np.ndarray, transform: np.ndarray) -> np.ndarray:
    points, transform = _points(points), _pose(transform)
    c, s = math.cos(transform[2]), math.sin(transform[2])
    return points @ np.array([[c, s], [-s, c]]) + transform[:2]


def compose_pose(transform: np.ndarray, pose: np.ndarray) -> np.ndarray:
    transform, pose = _pose(transform), _pose(pose)
    point = transform_points(pose[None, :2], transform)[0]
    heading = transform[2] + pose[2]
    return np.array([*point, math.atan2(math.sin(heading), math.cos(heading))])


def anchor_transform(initial_pose: np.ndarray, odom_pose: np.ndarray) -> np.ndarray:
    """Return track_map <- odom from simultaneous known and measured base poses."""
    initial_pose, odom_pose = _pose(initial_pose), _pose(odom_pose)
    yaw = initial_pose[2] - odom_pose[2]
    yaw = math.atan2(math.sin(yaw), math.cos(yaw))
    offset = transform_points(odom_pose[None, :2], [0.0, 0.0, yaw])[0]
    return np.array([*(initial_pose[:2] - offset), yaw])


def scan_points(
    ranges: np.ndarray,
    angle_min: float,
    angle_increment: float,
    range_min: float,
    range_max: float,
    transform: np.ndarray,
) -> np.ndarray:
    """Project valid measurements using the caller's scan-time sensor transform."""
    values = np.asarray(ranges, dtype=float)
    if values.ndim != 1:
        raise ValueError('Laser ranges must be one-dimensional')
    if not all(math.isfinite(v) for v in (angle_min, angle_increment, range_min)):
        raise ValueError('Invalid laser angle or minimum range')
    if math.isnan(range_max) or range_max <= range_min or range_min < 0:
        raise ValueError('Invalid laser range interval')
    angles = angle_min + np.arange(len(values)) * angle_increment
    keep = np.isfinite(values) & (values > range_min) & (values < range_max)
    points = np.c_[
        values[keep] * np.cos(angles[keep]), values[keep] * np.sin(angles[keep])
    ]
    return transform_points(points, transform)


class RoadMask:
    """Drawing road envelope; this is not a LiDAR localization occupancy map."""

    def __init__(
        self,
        path: str | Path,
        width: float = 2.44,
        height: float = 2.225,
    ) -> None:
        if not math.isfinite(width + height) or min(width, height) <= 0:
            raise ValueError('Road-board dimensions must be positive')
        self.width, self.height = width, height
        mask = np.asarray(Image.open(path).convert('L')) >= 250
        self.sx, self.sy = width / mask.shape[1], height / mask.shape[0]
        padded = np.pad(mask, 1, constant_values=False)
        distance = distance_transform_edt(padded, sampling=(self.sy, self.sx))
        self.distance = distance[1:-1, 1:-1] - 0.5 * math.hypot(self.sx, self.sy)

    def contains(self, points: np.ndarray, clearance: float = 0.0) -> np.ndarray:
        points = _points(points)
        if not math.isfinite(clearance) or clearance < 0:
            raise ValueError('Clearance must be finite and nonnegative')
        coordinates = [
            self.distance.shape[0] - points[:, 1] / self.sy - 0.5,
            points[:, 0] / self.sx - 0.5,
        ]
        distances = map_coordinates(
            self.distance,
            coordinates,
            order=1,
            mode='constant',
            cval=-1.0,
        )
        return distances > clearance

    def footprint_clear(
        self,
        poses: np.ndarray,
        front: float = 0.06,
        rear: float = 0.076,
        half_width: float = 0.06,
        margin: float = 0.005,
    ) -> bool:
        poses = np.asarray(poses, dtype=float)
        if poses.ndim != 2 or poses.shape[1] != 3 or not len(poses):
            raise ValueError('Footprint poses must have shape N x 3 and be nonempty')
        if not np.isfinite(poses).all():
            raise ValueError('Footprint poses must be finite')
        if (
            min(front, rear, half_width) <= 0
            or not all(math.isfinite(v) for v in (front, rear, half_width, margin))
            or margin < 0
        ):
            raise ValueError('Invalid footprint dimensions or margin')
        spacing = min(0.005, self.sx, self.sy)
        xs = np.linspace(-rear, front, math.ceil((rear + front) / spacing) + 1)
        ys = np.linspace(
            -half_width,
            half_width,
            math.ceil(2 * half_width / spacing) + 1,
        )
        local = np.stack(np.meshgrid(xs, ys), axis=-1).reshape(-1, 2)
        # Cover the area between samples, not merely the rectangle's perimeter.
        coverage = 0.5 * math.hypot(xs[1] - xs[0], ys[1] - ys[0])
        for pose in poses:
            if not self.contains(
                transform_points(local, pose),
                margin + coverage,
            ).all():
                return False
        return True


def blocked_edges(
    nodes: dict[int, dict],
    edges: dict[int, dict],
    obstacles: np.ndarray,
    clearance: float = 0.10,
) -> set[int]:
    """Disc-inflate live obstacle points and test whole directed edge segments."""
    obstacles = _points(obstacles)
    if not math.isfinite(clearance) or clearance <= 0:
        raise ValueError('Obstacle clearance must be positive')
    if not len(obstacles):
        return set()
    tree, blocked = cKDTree(obstacles), set()
    for edge_id, edge in edges.items():
        a, b = nodes[edge['start']], nodes[edge['end']]
        origin = np.array([a['x'], a['y']])
        delta = np.array([b['x'], b['y']]) - origin
        length2 = float(delta @ delta)
        near = tree.query_ball_point(
            origin + delta / 2,
            math.sqrt(length2) / 2 + clearance,
        )
        if not near:
            continue
        offset = obstacles[near] - origin
        fraction = np.clip(offset @ delta / max(length2, 1e-20), 0, 1)
        distance = np.linalg.norm(offset - fraction[:, None] * delta, axis=1)
        if np.any(distance <= clearance):
            blocked.add(int(edge_id))
    return blocked
