"""Point-to-line scan matching for 2D laser odometry. Free of ROS."""

import math
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

Pose = tuple[float, float, float]  # x, y, yaw


@dataclass
class Match:
    pose: Pose  # Transform that maps current points into the reference frame.
    cov: np.ndarray  # 3x3 covariance of (x, y, yaw).
    rmse_m: float
    inliers: int


def scan_points(
    ranges: np.ndarray,
    angle_min: float,
    angle_inc: float,
    r_min: float,
    r_max: float,
    step: int = 1,
) -> np.ndarray:
    """Convert a scan to Nx2 points in the laser frame, in scan order."""
    r = np.asarray(ranges, dtype=float)
    ang = angle_min + angle_inc * np.arange(r.size)
    ok = np.isfinite(r) & (r > r_min) & (r < r_max)
    idx = np.nonzero(ok)[0][::step]
    return np.column_stack((r[idx] * np.cos(ang[idx]), r[idx] * np.sin(ang[idx])))


def transform(points: np.ndarray, pose: Pose) -> np.ndarray:
    """Apply pose (x, y, yaw) to Nx2 points."""
    x, y, yaw = pose
    c, s = math.cos(yaw), math.sin(yaw)
    return points @ np.array([[c, s], [-s, c]]) + np.array([x, y])


def compose(a: Pose, b: Pose) -> Pose:
    """Return a then b, with b expressed in the frame of a."""
    c, s = math.cos(a[2]), math.sin(a[2])
    yaw = math.atan2(math.sin(a[2] + b[2]), math.cos(a[2] + b[2]))
    return a[0] + c * b[0] - s * b[1], a[1] + s * b[0] + c * b[1], yaw


def inverse(p: Pose) -> Pose:
    """Return the inverse transform."""
    c, s = math.cos(p[2]), math.sin(p[2])
    return -c * p[0] - s * p[1], s * p[0] - c * p[1], -p[2]


def normals(points: np.ndarray, max_gap_m: float = 0.05) -> tuple:
    """Estimate unit normals from scan-order neighbours; flag points with none."""
    n = len(points)
    out = np.zeros_like(points)
    valid = np.zeros(n, dtype=bool)
    if n < 3:
        return out, valid
    prev, nxt = points[:-2], points[2:]
    tangent = nxt - prev
    length = np.linalg.norm(tangent, axis=1)
    near = (np.linalg.norm(points[1:-1] - prev, axis=1) < max_gap_m) & (
        np.linalg.norm(nxt - points[1:-1], axis=1) < max_gap_m
    )
    good = near & (length > 1e-6)
    t = tangent[good] / length[good, None]
    out[1:-1][good] = np.column_stack((-t[:, 1], t[:, 0]))
    valid[1:-1] = good
    return out, valid


class Reference:
    """Keyframe points with line normals and a KD-tree, built once per keyframe."""

    def __init__(self, points: np.ndarray, max_gap_m: float = 0.05) -> None:
        nrm, ok = normals(points, max_gap_m)
        self.points = points[ok]
        self.normals = nrm[ok]
        self.tree = cKDTree(self.points) if len(self.points) else None


def match(
    current: np.ndarray,
    reference: Reference,
    guess: Pose = (0.0, 0.0, 0.0),
    iterations: int = 20,
    max_dist_m: float = 0.08,
    min_inliers: int = 40,
) -> Match | None:
    """Find the pose mapping current points onto reference lines (Gauss-Newton)."""
    ref, nrm = reference.points, reference.normals
    if reference.tree is None or len(ref) < min_inliers or len(current) < min_inliers:
        return None
    pose = np.array(guess, dtype=float)
    gate = max_dist_m
    for _ in range(iterations):
        moved = transform(current, tuple(pose))
        dist, idx = reference.tree.query(moved, distance_upper_bound=gate)
        keep = np.isfinite(dist)
        if keep.sum() < min_inliers:
            return None
        p, q, n = current[keep], ref[idx[keep]], nrm[idx[keep]]
        m = moved[keep]
        r = ((m - q) * n).sum(axis=1)
        c, s = math.cos(pose[2]), math.sin(pose[2])
        dp = np.column_stack((-s * p[:, 0] - c * p[:, 1], c * p[:, 0] - s * p[:, 1]))
        jac = np.column_stack((n[:, 0], n[:, 1], (dp * n).sum(axis=1)))
        hess = jac.T @ jac
        step = np.linalg.lstsq(hess, -jac.T @ r, rcond=None)[0]
        pose += step
        gate = max(0.02, 0.7 * gate)
        if abs(step[0]) + abs(step[1]) < 1e-5 and abs(step[2]) < 1e-5:
            break
    rmse = float(math.sqrt((r**2).mean()))
    sigma2 = max(rmse, 0.003) ** 2
    try:
        cov = sigma2 * np.linalg.inv(hess)
    except np.linalg.LinAlgError:
        return None
    pose[2] = math.atan2(math.sin(pose[2]), math.cos(pose[2]))
    return Match((float(pose[0]), float(pose[1]), float(pose[2])), cov, rmse, len(r))
