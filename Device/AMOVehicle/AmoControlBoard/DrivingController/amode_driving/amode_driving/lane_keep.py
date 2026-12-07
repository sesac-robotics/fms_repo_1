"""Camera help on the straight right after a corner. Free of ROS.

Normal driving is left to the path controller. When the controller finishes
a corner (its turn rate drops below turn_threshold), the camera lane estimate
(lane centre offset and heading, robot frame, left positive) is blended into
the turn rate for exit_window_s seconds. The camera share fades in over
fade_in_s and then fades out to zero, so there is no step at either end.
"""

import math
from dataclasses import dataclass


@dataclass
class KeepConfig:
    k_offset: float = 5.0  # rad/s per metre of lane-centre offset.
    k_heading: float = 1.5  # rad/s per radian of lane heading.
    blend: float = 0.7  # Peak share of the camera command.
    max_turn: float = 0.3  # Limit of the camera command, rad/s.
    turn_threshold: float = 0.45  # Controller turn rate above this = corner.
    min_corner_s: float = 0.5  # Shorter turning is a wiggle, not a corner.
    exit_window_s: float = 2.5  # Camera help after a corner ends.
    fade_in_s: float = 0.3
    smooth: float = 0.5  # Low-pass weight of a new camera command (1 = none).
    min_speed: float = 0.02
    lane_width: float = 0.20
    width_tol: float = 0.03
    max_heading_deg: float = 20.0
    min_sides: int = 2  # 1 also trusts a single visible line.


def trusted(est: dict | None, cfg: KeepConfig) -> bool:
    if not est:
        return False
    sides = est.get('sides') or 0
    width = est.get('width_m')
    heading = est.get('heading_deg')
    if sides == 2:
        width_ok = width is not None and abs(width - cfg.lane_width) <= cfg.width_tol
    else:
        width_ok = sides >= cfg.min_sides
    return bool(
        est.get('valid')
        and sides >= cfg.min_sides
        and width_ok
        and heading is not None
        and abs(heading) <= cfg.max_heading_deg
        and est.get('offset_m') is not None
    )


class ExitKeeper:
    """Tracks corners and returns the turn rate to send."""

    def __init__(self, cfg: KeepConfig) -> None:
        self.cfg = cfg
        self.turn_start: float | None = None
        self.exit_time: float | None = None
        self.vision = 0.0

    def weight(self, t: float) -> float:
        if self.exit_time is None:
            return 0.0
        dt = t - self.exit_time
        if dt >= self.cfg.exit_window_s:
            self.exit_time = None
            return 0.0
        fade_in = min(1.0, dt / self.cfg.fade_in_s) if self.cfg.fade_in_s > 0 else 1.0
        return self.cfg.blend * fade_in * (1.0 - dt / self.cfg.exit_window_s)

    def update(
        self, t: float, v: float, w: float, est: dict | None
    ) -> tuple[float, float]:
        """Return (turn rate, camera share used)."""
        cfg = self.cfg
        if v < cfg.min_speed:
            self.turn_start = self.exit_time = None
            return w, 0.0
        if abs(w) > cfg.turn_threshold:
            if self.turn_start is None:
                self.turn_start = t
            self.exit_time = None
            return w, 0.0
        if self.turn_start is not None:
            if t - self.turn_start >= cfg.min_corner_s:
                self.exit_time = t
                self.vision = 0.0
            self.turn_start = None
        share = self.weight(t)
        if share <= 0.0 or not trusted(est, cfg):
            return w, 0.0
        raw = cfg.k_offset * est['offset_m'] + cfg.k_heading * math.radians(
            est['heading_deg']
        )
        raw = max(-cfg.max_turn, min(cfg.max_turn, raw))
        self.vision += cfg.smooth * (raw - self.vision)
        return (1 - share) * w + share * self.vision, share
