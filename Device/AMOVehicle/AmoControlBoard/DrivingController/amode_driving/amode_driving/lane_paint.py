"""Find the lane the robot is in from painted lines. Free of ROS.

Paint pixels are projected onto the floor with the camera calibration, then
the heading that makes the lines sharpest is searched, and the pair of lines
whose spacing best matches the lane width is taken as the lane.
"""

import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import yaml


@dataclass
class LaneEstimate:
    valid: bool
    reason: str
    offset_m: float = math.nan  # Lane centre at x = 0; positive is to the left.
    heading_rad: float = math.nan  # Lane direction relative to robot; left positive.
    width_m: float = math.nan
    left_m: float = math.nan  # Left boundary at x = 0.
    right_m: float = math.nan
    sides: int = 0  # 2 when both boundaries were seen.


class GroundProjector:
    """Pixel to floor (base_footprint) mapping from a V4-style calibration."""

    def __init__(self, calibration: dict) -> None:
        k = np.asarray(calibration['camera_matrix'], float)
        t = np.asarray(calibration['optical_to_base'], float)
        self.size = tuple(int(v) for v in calibration['image_size'])
        self.dist = np.asarray(calibration.get('distortion_coefficients', [0] * 5))
        self.k = k
        base_to_cam = np.linalg.inv(t)
        g = k @ np.column_stack(
            (base_to_cam[:3, 0], base_to_cam[:3, 1], base_to_cam[:3, 3])
        )
        self.image_to_ground = np.linalg.inv(g)
        self.ground_to_image = g

    @classmethod
    def load(cls, path: str | Path) -> 'GroundProjector':
        return cls(yaml.safe_load(Path(path).read_text()))

    def row_for(self, x_m: float) -> int:
        """Image row of a floor point straight ahead at distance x."""
        p = self.ground_to_image @ np.array([x_m, 0.0, 1.0])
        return int(np.clip(p[1] / p[2], 0, self.size[1] - 1))

    def to_ground(self, pixels: np.ndarray) -> np.ndarray:
        if np.any(self.dist):
            pixels = cv2.undistortPoints(
                pixels.reshape(-1, 1, 2).astype(np.float32), self.k, self.dist, P=self.k
            ).reshape(-1, 2)
        h = np.column_stack((pixels, np.ones(len(pixels)))) @ self.image_to_ground.T
        return h[:, :2] / h[:, 2:3]


def paint_mask(bgr: np.ndarray, min_area: int = 0) -> np.ndarray:
    """White or yellow paint on a dark board.

    min_area drops small blobs, so speckled carpet next to the board is not
    taken for paint; tape lines and dashes are much larger connected blobs.
    """
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    white = (v > 170) & (s < 60)
    yellow = (h > 15) & (h < 40) & (s > 70) & (v > 120)
    mask = white | yellow
    if min_area <= 0:
        return mask
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    keep = stats[:, cv2.CC_STAT_AREA] >= min_area
    keep[0] = False
    return keep[labels]


class LaneFinder:
    def __init__(
        self,
        projector: GroundProjector,
        lane_width_m: float = 0.19,
        x_range_m: tuple[float, float] = (0.15, 0.55),
        y_limit_m: float = 0.30,
        max_heading_deg: float = 25.0,
        width_tolerance_m: float = 0.05,
        centre_mark_m: float = 0.03,
        min_points: int = 60,
        pixel_step: int = 2,
        min_area: int = 12,
    ) -> None:
        self.proj = projector
        self.width = lane_width_m
        self.x_range = x_range_m
        self.y_limit = y_limit_m
        self.headings = np.radians(
            np.arange(-max_heading_deg, max_heading_deg + 0.5, 1.0)
        )
        self.width_tol = width_tolerance_m
        self.centre_mark = centre_mark_m
        self.min_points = min_points
        self.step = pixel_step
        self.min_area = min_area
        self.top_row = projector.row_for(x_range_m[1])

    def floor_points(self, bgr: np.ndarray) -> np.ndarray:
        mask = paint_mask(bgr)[self.top_row :: self.step, :: self.step]
        vs, us = np.nonzero(mask)
        pixels = np.column_stack(
            (us * self.step, vs * self.step + self.top_row)
        ).astype(float)
        if not len(pixels):
            return np.empty((0, 2))
        g = self.proj.to_ground(pixels)
        keep = (
            (g[:, 0] > self.x_range[0])
            & (g[:, 0] < self.x_range[1])
            & (np.abs(g[:, 1]) < self.y_limit)
        )
        return g[keep]

    def find(self, bgr: np.ndarray) -> LaneEstimate:
        if bgr.shape[1::-1] != self.proj.size:
            return LaneEstimate(False, 'IMAGE_SIZE_MISMATCH')
        pts = self.floor_points(bgr)
        if len(pts) < self.min_points:
            return LaneEstimate(False, 'NO_PAINT')
        bins = np.arange(-self.y_limit, self.y_limit + 1e-9, 0.01)
        # Lines along the lane collapse into sharp peaks at the right heading.
        best = None
        for psi in self.headings:
            yy = pts[:, 1] - pts[:, 0] * math.tan(psi)
            hist, _ = np.histogram(yy, bins)
            score = np.sort(hist)[-2:].sum()
            if best is None or score > best[0]:
                best = (score, psi, hist)
        _, psi, hist = best
        peaks = self.peaks(hist, bins)
        left = [p for p in peaks if p > self.centre_mark]
        right = [p for p in peaks if p < -self.centre_mark]
        pair = self.best_pair(left, right)
        y0 = pts[:, 1] - pts[:, 0] * math.tan(psi)
        if pair is not None:
            yl, sl = self.refine(pts, y0, pair[0])
            yr, sr = self.refine(pts, y0, pair[1])
            heading = math.atan((sl + sr) / 2)
            return LaneEstimate(True, '', (yl + yr) / 2, heading, yl - yr, yl, yr, 2)
        if left or right:  # One side only: place the centre half a lane away.
            side = min(left) if left else max(right)
            y, slope = self.refine(pts, y0, side)
            centre = y - self.width / 2 if side > 0 else y + self.width / 2
            return LaneEstimate(
                True,
                'ONE_SIDE',
                centre,
                math.atan(slope),
                math.nan,
                y if side > 0 else math.nan,
                y if side < 0 else math.nan,
                1,
            )
        return LaneEstimate(False, 'NO_LANE_LINES')

    def peaks(self, hist: np.ndarray, bins: np.ndarray) -> list[float]:
        """Bin centres that stand clearly above the transverse-line background."""
        floor = max(np.median(hist) * 4, self.min_points / 3)
        out = []
        for i in range(1, len(hist) - 1):
            if hist[i] >= floor and hist[i] >= hist[i - 1] and hist[i] > hist[i + 1]:
                out.append(float(bins[i] + 0.005))
        return out

    def best_pair(self, left: list[float], right: list[float]) -> tuple | None:
        best = None
        for yl in left:
            for yr in right:
                err = abs((yl - yr) - self.width)
                if err <= self.width_tol and (best is None or err < best[0]):
                    best = (err, yl, yr)
        return None if best is None else best[1:]

    @staticmethod
    def refine(pts: np.ndarray, y0: np.ndarray, peak: float) -> tuple[float, float]:
        """Fit y = a + b*x to points near one boundary; return (a, b)."""
        near = np.abs(y0 - peak) < 0.015
        if near.sum() < 5 or np.ptp(pts[near, 0]) < 0.03:
            return peak, 0.0
        b, a = np.polyfit(pts[near, 0], pts[near, 1], 1)
        return float(a), float(b)


def yellow_lines(
    finder: LaneFinder, bgr: np.ndarray, x_ref: float = 0.30
) -> list[tuple[float, float]]:
    """Yellow tape lines in the robot frame: (sideways offset at x_ref, heading).

    Only yellow paint is used, so white arrows and dashes cannot be mistaken for
    the edge tape. Each line comes from a heading-aligned histogram peak.
    """
    sub = bgr[finder.top_row :: finder.step, :: finder.step]
    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    mask = ((h > 15) & (h < 40) & (s > 70) & (v > 120)).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    keep = stats[:, cv2.CC_STAT_AREA] >= finder.min_area
    keep[0] = False
    vs, us = np.nonzero(keep[labels])
    if len(vs) < finder.min_points / 2:
        return []
    pixels = np.column_stack(
        (us * finder.step, vs * finder.step + finder.top_row)
    ).astype(float)
    g = finder.proj.to_ground(pixels)
    pts = g[
        (g[:, 0] > finder.x_range[0])
        & (g[:, 0] < finder.x_range[1])
        & (np.abs(g[:, 1]) < finder.y_limit)
    ]
    if len(pts) < finder.min_points / 2:
        return []
    bins = np.arange(-finder.y_limit, finder.y_limit + 1e-9, 0.01)
    best = None
    for psi in finder.headings:
        hist, _ = np.histogram(pts[:, 1] - pts[:, 0] * math.tan(psi), bins)
        score = np.sort(hist)[-2:].sum()
        if best is None or score > best[0]:
            best = (score, psi, hist)
    _, psi, hist = best
    y0 = pts[:, 1] - pts[:, 0] * math.tan(psi)
    out = []
    for peak in finder.peaks(hist, bins):
        a, b = finder.refine(pts, y0, peak)
        out.append((a + b * x_ref, math.degrees(math.atan(b))))
    return out


def white_lines(
    finder: LaneFinder, bgr: np.ndarray, x_ref: float = 0.30
) -> list[tuple[float, float]]:
    """White lane-divider lines (dashes) in the robot frame, like yellow_lines.

    Only thin, elongated white blobs count, so arrows, crosswalks and other
    wide markings are left out. Dashes along one divider line up into one
    histogram peak.
    """
    sub = bgr[finder.top_row :: finder.step, :: finder.step]
    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    mask = ((hsv[..., 2] > 170) & (hsv[..., 1] < 60)).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    w = stats[:, cv2.CC_STAT_WIDTH].astype(float)
    h = stats[:, cv2.CC_STAT_HEIGHT].astype(float)
    area = stats[:, cv2.CC_STAT_AREA]
    long_side, short_side = np.maximum(w, h), np.maximum(1.0, np.minimum(w, h))
    fill = area / np.maximum(1.0, w * h)
    thin = (long_side >= 3 * short_side) | (fill < 0.35)
    keep = (area >= finder.min_area) & thin & (area <= 0.02 * mask.size)
    keep[0] = False
    vs, us = np.nonzero(keep[labels])
    if len(vs) < finder.min_points / 4:
        return []
    pixels = np.column_stack(
        (us * finder.step, vs * finder.step + finder.top_row)
    ).astype(float)
    g = finder.proj.to_ground(pixels)
    pts = g[
        (g[:, 0] > finder.x_range[0])
        & (g[:, 0] < finder.x_range[1])
        & (np.abs(g[:, 1]) < finder.y_limit)
    ]
    if len(pts) < finder.min_points / 4:
        return []
    bins = np.arange(-finder.y_limit, finder.y_limit + 1e-9, 0.01)
    best = None
    for psi in finder.headings:
        hist, _ = np.histogram(pts[:, 1] - pts[:, 0] * math.tan(psi), bins)
        score = np.sort(hist)[-2:].sum()
        if best is None or score > best[0]:
            best = (score, psi, hist)
    _, psi, hist = best
    y0 = pts[:, 1] - pts[:, 0] * math.tan(psi)
    out = []
    for peak in finder.peaks(hist, bins):
        a, b = finder.refine(pts, y0, peak)
        out.append((a + b * x_ref, math.degrees(math.atan(b))))
    return out
