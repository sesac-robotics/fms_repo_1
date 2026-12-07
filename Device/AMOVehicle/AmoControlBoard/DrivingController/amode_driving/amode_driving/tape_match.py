"""Match camera-seen yellow tape to the known tape map. Free of ROS.

Yellow floor tape (outer line, building outlines, centre lines) is projected to
the ground in the robot frame, placed in the map with the current pose, and
aligned to the tape map by point-to-line Gauss-Newton on (dx, dy, dyaw).
Curved tape at corners fixes both axes; a straight line fixes only its normal,
so corrections are kept only along well-constrained directions.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree


@dataclass(frozen=True)
class TapeFix:
    dx: float
    dy: float
    dyaw: float
    inliers: int
    rmse: float
    axes: int  # Number of constrained translation axes (0, 1 or 2).


class TapeMatcher:
    def __init__(self, points: np.ndarray) -> None:
        self.points = np.asarray(points, float)
        self.tree = cKDTree(self.points)
        # Tape direction from neighbours within 2 cm gives the normal.
        _, idx = self.tree.query(self.points, k=5)
        normals = []
        for nb in idx:
            q = self.points[nb] - self.points[nb].mean(0)
            w, v = np.linalg.eigh(q.T @ q)
            normals.append(v[:, 0])
        self.normals = np.array(normals)

    @classmethod
    def from_json(cls, path: str | Path) -> 'TapeMatcher':
        return cls(np.array(json.loads(Path(path).read_text())['points']))

    def match(
        self,
        ground: np.ndarray,
        pose: tuple[float, float, float],
        max_dist_m: float = 0.03,
        iterations: int = 8,
        start_dist_m: float = 0.08,
        min_inliers: int = 40,
        min_strength: float = 0.15,
    ) -> TapeFix | None:
        """Return the pose correction that best lays ground points on the tape."""
        x, y, yaw = pose
        dx = dy = dyaw = 0.0
        # Coarse to fine: a wide capture radius first so 5-8 cm errors are
        # caught, then the tight radius for the final fit and the checks.
        radii = [start_dist_m, (start_dist_m + max_dist_m) / 2] + [
            max_dist_m
        ] * iterations
        for radius in radii:
            c, s = math.cos(yaw + dyaw), math.sin(yaw + dyaw)
            t = np.array([x + dx, y + dy])
            p = ground @ np.array([[c, s], [-s, c]]) + t
            dist, idx = self.tree.query(p, distance_upper_bound=radius)
            ok = np.isfinite(dist)
            if ok.sum() < min_inliers:
                return None
            n = self.normals[idx[ok]]
            r = ((p[ok] - self.points[idx[ok]]) * n).sum(1)
            rel = p[ok] - t
            j = np.column_stack(
                (n[:, 0], n[:, 1], n[:, 1] * rel[:, 0] - n[:, 0] * rel[:, 1])
            )
            h = j.T @ j
            step = np.linalg.lstsq(h + 1e-6 * np.eye(3), -j.T @ r, rcond=None)[0]
            dx, dy, dyaw = dx + step[0], dy + step[1], dyaw + step[2]
            if radius == max_dist_m and np.abs(step).max() < 1e-4:
                break
        rmse = float(np.sqrt(np.mean(r**2)))
        if math.hypot(dx, dy) > start_dist_m + 0.01:
            return None  # Ran away to another tape: not a correction.
        # Keep translation only along directions the tape actually constrains.
        w, v = np.linalg.eigh(h[:2, :2] / ok.sum())
        strong = w > min_strength * w.max()
        if w.max() <= 0:
            return None
        move = np.array([dx, dy])
        kept = sum(
            ((move @ v[:, i]) * v[:, i] for i in range(2) if strong[i]), np.zeros(2)
        )
        return TapeFix(
            float(kept[0]),
            float(kept[1]),
            float(dyaw),
            int(ok.sum()),
            rmse,
            int(strong.sum()),
        )
