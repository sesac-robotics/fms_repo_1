"""Lateral position correction from camera lane detections. Free of ROS.

The camera measures where the robot really sits inside its lane. AMCL gives
where the robot thinks it sits relative to the lane graph. On straight lanes
the difference is a lateral localisation error that can be fed back to AMCL.
"""

import json
import math
import statistics
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class LaneFix:
    """Robot position relative to the nearest straight lane of the graph."""

    lateral_m: float  # Robot left of the lane centreline is positive.
    normal: tuple[float, float]  # Unit vector to the left of the lane direction.


class StraightLanes:
    """Straight lane segments (edge kind 'lane') of a lane graph GeoJSON."""

    def __init__(self, segments: np.ndarray) -> None:
        self.a = segments[:, 0]
        self.b = segments[:, 1]
        d = self.b - self.a
        length = np.hypot(d[:, 0], d[:, 1])
        keep = length > 1e-4
        self.a, self.b, d, length = self.a[keep], self.b[keep], d[keep], length[keep]
        self.u = d / length[:, None]
        self.len_sq = length**2
        self.heading = np.arctan2(self.u[:, 1], self.u[:, 0])
        self.straight = self._straight_mask()

    def _straight_mask(self, reach: int = 8, tol_rad: float = math.radians(2)):
        """Mark segments whose neighbours along the chain keep the same heading."""
        key = lambda q: (round(float(q[0]), 4), round(float(q[1]), 4))  # noqa: E731
        nxt = {key(a): i for i, a in enumerate(self.a)}
        prv = {key(b): i for i, b in enumerate(self.b)}
        mask = np.ones(len(self.a), bool)
        for i in range(len(self.a)):
            for links, end in ((nxt, self.b), (prv, self.a)):
                j = i
                for _ in range(reach):
                    j = links.get(key(end[j]))
                    if j is None:
                        break
                    diff = (self.heading[j] - self.heading[i] + math.pi) % (2 * math.pi)
                    if abs(diff - math.pi) > tol_rad:
                        mask[i] = False
                        break
        return mask

    @classmethod
    def from_geojson(cls, path: str | Path) -> 'StraightLanes':
        features = json.loads(Path(path).read_text())['features']
        segs = [
            f['geometry']['coordinates']
            for f in features
            if f['geometry']['type'] == 'LineString'
            and f['properties'].get('metadata', {}).get('kind') == 'lane'
        ]
        return cls(np.asarray(segs, float)[:, :, :2])

    def locate(
        self,
        x: float,
        y: float,
        yaw: float,
        max_dist_m: float = 0.06,
        max_angle_rad: float = math.radians(10),
    ) -> LaneFix | None:
        """Return the lateral offset on an aligned straight lane, if any."""
        p = np.array([x, y])
        t = np.clip(((p - self.a) * (self.b - self.a)).sum(1) / self.len_sq, 0, 1)
        foot = self.a + t[:, None] * (self.b - self.a)
        dist = np.hypot(*(p - foot).T)
        angle = np.abs((self.heading - yaw + math.pi) % (2 * math.pi) - math.pi)
        ok = (dist <= max_dist_m) & (angle <= max_angle_rad) & self.straight
        if not ok.any():
            return None
        i = int(np.argmin(np.where(ok, dist, np.inf)))
        n = np.array([-self.u[i, 1], self.u[i, 0]])
        return LaneFix(float((p - foot[i]) @ n), (float(n[0]), float(n[1])))


def usable(estimate: dict, lane_width_m: float = 0.19) -> bool:
    """Only trust detections with both lane lines, sane width and heading."""
    width = estimate.get('width_m')
    heading = estimate.get('heading_deg')
    return bool(
        estimate.get('valid')
        and estimate.get('sides') == 2
        and width is not None
        and abs(width - lane_width_m) < 0.03
        and heading is not None
        and abs(heading) < 8.0
    )


class LateralCorrector:
    """Collect vision-minus-map lateral errors and decide when to correct."""

    def __init__(
        self,
        samples: int = 5,
        max_spread_m: float = 0.012,
        min_correction_m: float = 0.01,
        max_correction_m: float = 0.08,
    ) -> None:
        self.samples = samples
        self.max_spread = max_spread_m
        self.min_corr = min_correction_m
        self.max_corr = max_correction_m
        self.errors: list[float] = []

    def add(self, vision_offset_m: float, fix: LaneFix) -> float | None:
        """Add one sample; return a lateral correction (m) when it is consistent.

        vision_offset_m is the lane centre relative to the robot (left positive),
        so the robot sits at -vision_offset_m from the lane centre.
        """
        self.errors.append(-vision_offset_m - fix.lateral_m)
        self.errors = self.errors[-self.samples :]
        if len(self.errors) < self.samples:
            return None
        median = statistics.median(self.errors)
        spread = max(abs(e - median) for e in self.errors)
        if (
            spread > self.max_spread
            or not self.min_corr <= abs(median) <= self.max_corr
        ):
            return None
        self.errors.clear()
        return median

    def reset(self) -> None:
        self.errors.clear()
