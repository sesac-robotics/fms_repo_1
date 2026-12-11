"""Straight-line route estimates between named places, for unit tests.

The simulation uses lane-graph estimates on the shared map (trips.LaneRoutes),
so the FMS and the vehicle see the same path.
"""

from __future__ import annotations

import math
from collections.abc import Mapping


class StraightLineRoutes:
    map_frame = None  # Test coordinates have no registered map.

    def __init__(self, places: Mapping[str, tuple[float, float]], speed_mps: float):
        if speed_mps <= 0:
            raise ValueError('speed_mps must be positive')
        self.places = dict(places)
        self.speed = speed_mps

    def from_pose(self, x_m: float, y_m: float, place_key: str) -> float | None:
        target = self.places.get(place_key)
        if target is None:
            return None
        return math.dist((x_m, y_m), target) / self.speed

    def between(self, from_key: str, to_key: str) -> float | None:
        start = self.places.get(from_key)
        if start is None:
            return None
        return self.from_pose(start[0], start[1], to_key)
