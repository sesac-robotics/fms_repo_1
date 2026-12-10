"""Curvature of a seen lane: smoothing and three point circles (metres)."""

from __future__ import annotations

import math

from amode_drive.follow import Limits
from amode_drive.geometry import Point, Polyline


def smooth(pts: list[Point]) -> list[Point]:
    """Three point moving average of the inner points (camera noise)."""
    return [
        tuple((a[i] + b[i] + c[i]) / 3 for i in (0, 1))
        for a, b, c in zip(pts, pts[1:], pts[2:], strict=False)
    ]


def circle(path: Polyline, s: float, half: float = 0.1) -> float:
    """Signed curvature (left positive) of the circle through three path
    points 2 * half apart; positions ride over camera noise better than
    headings do."""
    a, b, c = (path.at(s + k * half)[:2] for k in (-1, 0, 1))
    cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
    den = math.dist(a, b) * math.dist(b, c) * math.dist(a, c)
    return 0.0 if den < 1e-9 else 2 * cross / den


def curve_cap(lim: Limits, path: Polyline, s0: float, v: float) -> float:
    reach, k, s = 0.12 + v * v / (2 * lim.brake), 0.0, s0
    while s <= s0 + reach:
        k = max(k, abs(circle(path, s + 0.1)))
        s += 0.04
    return lim.v_max if k < 1e-6 else math.sqrt(lim.lateral / k)
