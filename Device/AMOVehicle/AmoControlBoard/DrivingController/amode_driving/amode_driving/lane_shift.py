"""Shift the planned path toward the lane the camera sees. Free of ROS.

AMCL can be a few centimetres off sideways, so the controller tracks the map
path while the real robot sits off the painted lane. The camera measures the
real offset from the lane centre. The difference between the two is the
sideways error of the pose estimate; shifting the path by that amount (slowly
filtered) makes the controller drive the real robot to the lane centre. The
controller stays the only thing that steers.

Two camera measurements feed it:
- tape: yellow tape lines matched against the tape map by position and
  direction (works with one line, e.g. only the board edge, ignores white
  arrows, and works anywhere the tape is locally straight). It also gives the
  heading error of the pose, which YawFix turns into occasional heading resets;
- centre: the lane centre from both lane lines (fallback without a tape map,
  straight path sections only).
"""

import math
from dataclasses import dataclass

import numpy as np

Point = tuple[float, float]


@dataclass
class ShiftConfig:
    gain: float = 0.15  # Filter weight per camera frame (about 1 s at 5.7 fps).
    decay_s: float = 4.0  # Without camera the shift fades with this time constant.
    max_shift: float = 0.06
    lane_width: float = 0.20
    width_tol: float = 0.03
    max_heading_deg: float = 10.0  # Camera lane heading and robot vs path.
    straight_m: float = 0.25  # Path must be straight this far around the robot.
    straight_deg: float = 8.0
    x_ref: float = 0.30  # Distance ahead where yellow lines are compared.
    tape_match: float = 0.07  # A measured line must be this close to a map line.
    tape_heading_tol_deg: float = 6.0  # ... and this close in direction.
    cam_y_offset: float = 0.0  # Camera sideways bias (added to measured lines).
    cam_yaw_offset_deg: float = 0.0  # Camera yaw bias (added to line headings).
    yaw_gain: float = 0.2  # Heading-error filter weight per frame.
    yaw_fix_deg: float = 1.5  # Reset the heading when the error is this large.
    yaw_min_frames: int = 8  # ... seen in this many consecutive frames.
    yaw_period_s: float = 3.0  # At most one heading reset this often.
    tape_straight_tol: float = 0.004  # Map tape must be this straight (m) to count.
    outlier: float = 0.05  # Ignore a frame this far from the current shift.


def signed_offset(p: Point, path: list[Point], seg: int) -> tuple[float, float]:
    """Return (offset of p left of the path segment, segment heading)."""
    (ax, ay), (bx, by) = path[seg], path[seg + 1]
    th = math.atan2(by - ay, bx - ax)
    return -math.sin(th) * (p[0] - ax) + math.cos(th) * (p[1] - ay), th


def is_straight(path: list[Point], seg: int, cfg: ShiftConfig) -> bool:
    n = max(1, round(cfg.straight_m / max(1e-6, math.dist(path[0], path[1]))))
    lo, hi = max(0, seg - n), min(len(path) - 1, seg + n)
    if hi - lo < 2:
        return False
    a = math.atan2(path[lo + 1][1] - path[lo][1], path[lo + 1][0] - path[lo][0])
    b = math.atan2(path[hi][1] - path[hi - 1][1], path[hi][0] - path[hi - 1][0])
    d = (b - a + math.pi) % (2 * math.pi) - math.pi
    return abs(math.degrees(d)) <= cfg.straight_deg


def shifted(path: list[Point], s: float) -> list[Point]:
    """Offset every point s metres to the left of the local path direction."""
    out = []
    for i, (x, y) in enumerate(path):
        j, k = (i, i + 1) if i + 1 < len(path) else (i - 1, i)
        th = math.atan2(path[k][1] - path[j][1], path[k][0] - path[j][0])
        out.append((x - s * math.sin(th), y + s * math.cos(th)))
    return out


def expected_lines(
    tape: np.ndarray,
    pose: tuple[float, float, float],
    x_ref: float,
    straight_tol: float = 0.004,
) -> list[tuple[float, float]]:
    """Map tape lines seen from the pose: (sideways offset at x_ref, heading).

    Each line is fitted over 0.2 m around x_ref, so its direction is the local
    tape direction in the robot frame. Lines that are not straight within
    straight_tol over that window (curves) get a NaN heading and are not used.
    """
    x, y, th = pose
    c, s = math.cos(th), math.sin(th)
    d = tape - (x, y)
    rx = c * d[:, 0] + s * d[:, 1]
    ry = -s * d[:, 0] + c * d[:, 1]
    near = (np.abs(rx - x_ref) < 0.03) & (np.abs(ry) < 0.3)
    ys = np.sort(ry[near])
    if not len(ys):
        return []
    out = []
    for g in np.split(ys, np.nonzero(np.diff(ys) > 0.03)[0] + 1):
        y0 = float(g.mean())
        dx = rx - x_ref
        sel = (np.abs(dx) < 0.10) & (np.abs(ry - y0) < 0.02 + np.abs(dx) * 0.5)
        if sel.sum() < 5 or np.ptp(rx[sel]) < 0.08:
            out.append((y0, math.nan))
            continue
        b, a = np.polyfit(rx[sel], ry[sel], 1)
        res = np.abs(ry[sel] - (a + b * rx[sel])).max()
        h = math.atan(b) if res <= straight_tol else math.nan
        out.append((float(a + b * x_ref), h))
    return out


def tape_fix(
    tape: np.ndarray,
    pose: tuple[float, float, float],
    yellow: list,
    cfg: ShiftConfig,
) -> tuple[float, float | None] | None:
    """Pose error from yellow lines: (sideways, heading) or None.

    sideways: how far the pose is left of the real robot (m).
    heading: how far the pose heading is left (counter-clockwise) of the real
    heading (rad), or None when no line direction could be compared.
    """
    expected = expected_lines(tape, pose, cfg.x_ref, cfg.tape_straight_tol)
    if not expected:
        return None
    tol = math.radians(cfg.tape_heading_tol_deg)
    lat, yaw = [], []
    for y_m, h_deg in yellow:
        y_m += cfg.cam_y_offset
        h_m = math.radians(h_deg + cfg.cam_yaw_offset_deg)
        y_e, h_e = min(expected, key=lambda e: abs(e[0] - y_m))
        if abs(y_m - y_e) > cfg.tape_match:
            continue
        if not math.isfinite(h_e) or abs(h_m - h_e) > tol:
            continue  # Curved tape (fits are unreliable) or a wrong pairing.
        yaw.append(h_m - h_e)
        lat.append(y_m - y_e)
    if not lat:
        return None
    eps = float(np.median(yaw)) if yaw else None
    # A heading error also moves the lines at x_ref by about x_ref * eps.
    d = float(np.median(lat)) - (cfg.x_ref * eps if eps is not None else 0.0)
    return d, eps


class YawFix:
    """Filters the heading error and decides when to reset the pose heading."""

    def __init__(self, cfg: ShiftConfig) -> None:
        self.cfg = cfg
        self.err = 0.0
        self.n = 0
        self.last_t = -math.inf
        self.last_fix = -math.inf

    def update(self, t: float, eps: float) -> float | None:
        cfg = self.cfg
        if t - self.last_t > 1.0:  # A gap: start over.
            self.err, self.n = 0.0, 0
        self.last_t = t
        self.err += cfg.yaw_gain * (eps - self.err) if self.n else eps - self.err
        self.n += 1
        if (
            self.n >= cfg.yaw_min_frames
            and abs(math.degrees(self.err)) >= cfg.yaw_fix_deg
            and t - self.last_fix >= cfg.yaw_period_s
        ):
            fix = self.err
            self.err, self.n, self.last_fix = 0.0, 0, t
            return fix
        return None


class ShiftFilter:
    def __init__(self, cfg: ShiftConfig) -> None:
        self.cfg = cfg
        self.shift = 0.0
        self.last_t: float | None = None
        self.last_used = -math.inf
        self.used = {'tape': 0, 'centre': 0}
        self.yaw_err: float | None = None  # Heading error of the last frame.
        self.pending: list[float] = []  # Recent frames rejected as outliers.

    def decay(self, t: float) -> None:
        if t - self.last_used < 0.5:  # The camera is feeding the filter.
            self.last_t = t
            return
        if self.last_t is not None and self.cfg.decay_s > 0:
            self.shift *= math.exp(-(t - self.last_t) / self.cfg.decay_s)
        self.last_t = t

    def update(
        self,
        t: float,
        est: dict,
        pose: tuple[float, float, float],
        path: list[Point],
        seg: int,
        tape: np.ndarray | None = None,
    ) -> bool:
        """Feed one camera estimate; return True when it was used."""
        cfg = self.cfg
        self.yaw_err = None
        error = None
        if tape is not None and est.get('yellow'):
            fix = tape_fix(tape, pose, est['yellow'], cfg)
            if fix is not None:
                error, self.yaw_err = fix
                self.used['tape'] += 1
        if error is None and is_straight(path, seg, cfg):
            _, th = signed_offset(pose[:2], path, seg)
            rel = (pose[2] - th + math.pi) % (2 * math.pi) - math.pi
            if abs(math.degrees(rel)) <= cfg.max_heading_deg:
                error = self.centre_error(est, pose, path, seg)
                if error is not None:
                    self.used['centre'] += 1
        if error is not None and (
            sum(self.used.values()) > 10 and abs(error - self.shift) > cfg.outlier
        ):
            # Far from the current shift: a glitch, or a real new error (e.g.
            # after a corner). Accept it once 3 such frames in a row agree.
            self.pending.append(error)
            self.pending = self.pending[-3:]
            if len(self.pending) == 3 and np.ptp(self.pending) <= 0.02:
                self.shift = float(np.mean(self.pending))
                self.pending = []
            else:
                error = None
        else:
            self.pending = []
        if error is None:
            self.yaw_err = None
            self.decay(t)
            return False
        self.last_t = self.last_used = t
        self.shift += cfg.gain * (error - self.shift)
        self.shift = max(-cfg.max_shift, min(cfg.max_shift, self.shift))
        return True

    def centre_error(self, est, pose, path, seg) -> float | None:
        cfg = self.cfg
        width = est.get('width_m')
        heading = est.get('heading_deg')
        offset = est.get('offset_m')
        if not (
            est.get('valid')
            and est.get('sides') == 2
            and width is not None
            and abs(width - cfg.lane_width) <= cfg.width_tol
            and heading is not None
            and abs(heading) <= cfg.max_heading_deg
            and offset is not None
        ):
            return None
        d_map, _ = signed_offset(pose[:2], path, seg)
        # path is the original (unshifted) lane centre. The pose says the robot
        # is d_map left of it, the camera says -offset. The difference is the
        # sideways pose error, which is the shift the path needs.
        return d_map + offset
