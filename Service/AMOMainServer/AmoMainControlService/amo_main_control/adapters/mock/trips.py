"""Trips on the shared F-17 lane graph for the simulation (simulated only).

A trip is the path a mock car drives: a short straight piece from where it is
onto the lane graph (when it starts off a lane, e.g. in a depot bay), the
shortest lane route, and a short piece to a place that is off the graph.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from amode_map.export import to_dict
from amode_map.graph import RoadGraph
from amode_map.route import crossings, plan

ON_LANE_M = 0.05  # Closer than this to a lane counts as being on it.

Point = tuple[float, float]


@dataclass(slots=True)
class Trip:
    target: str
    points: list[Point]
    cum: list[float]
    lanes: list[str | None]  # Lane of each segment; None off the lane graph.
    stops: list[tuple[float, str]] = field(default_factory=list)  # (m, head id)
    travelled: float = 0.0

    @property
    def length(self) -> float:
        return self.cum[-1]


def remaining_seconds(graph: RoadGraph, trip: Trip, speed_mps: float) -> float:
    """Moving time on the untravelled lane segments, excluding signal waits."""
    if not math.isfinite(speed_mps) or speed_mps <= 0:
        raise ValueError('Expected a finite positive planned speed')
    seconds = 0.0
    for start, end, lane in zip(trip.cum[:-1], trip.cum[1:], trip.lanes, strict=True):
        if end <= trip.travelled:
            continue
        limit = graph.speed_limit(lane) if lane else None
        metres = end - max(start, trip.travelled)
        seconds += metres / min(speed_mps, limit or speed_mps)
    return seconds


def load_graph() -> RoadGraph:
    return RoadGraph(to_dict())


def place_points(graph: RoadGraph) -> dict[str, Point]:
    return {key: point for key, (point, _) in graph.places.items()}


def plan_trip(
    graph: RoadGraph,
    pose: tuple[float, float, float | None],
    target: str,
    closed: frozenset[str] = frozenset(),
    *,
    bay: Point | None = None,
) -> Trip:
    """Route in map metres, optionally ending at a simulated bay inside the target."""
    x, y, yaw = pose
    lane, s, d = graph.locate((x, y), heading=yaw)
    if d > ON_LANE_M:
        off_graph = [
            k for k, v in graph.lanes.items() if v.road not in ('junction', 'link')
        ]
        lane, s, d = graph.locate((x, y), off_graph)
    route = plan(graph, (lane, s), graph.access(target), closed)
    points, lanes = [(x, y)], []
    for p, seg_lane in zip(route.points, [None, *route.lanes], strict=True):
        if math.dist(points[-1], p) > 1e-6:
            points.append(p)
            lanes.append(seg_lane)
    goal = bay if bay is not None else graph.places[target][0]
    if math.dist(points[-1], goal) > 1e-6:
        points.append(goal)
        lanes.append(None)
    if len(points) == 1:
        points.append(points[0])
        lanes.append(None)
    cum = [0.0]
    for a, b in zip(points, points[1:], strict=False):
        cum.append(cum[-1] + math.dist(a, b))
    lead = cum[1] if lanes and lanes[0] is None else 0.0
    heads = {line.id: line.signal for line in graph.stop_lines}
    stops = [(lead + at, heads[line]) for at, line in crossings(route, graph)]
    return Trip(target, points, cum, lanes, [(m, h) for m, h in stops if h])


def where(trip: Trip) -> tuple[float, float, float, str | None]:
    """(x, y, heading, lane) at the trip's travelled distance."""
    d = min(max(trip.travelled, 0.0), trip.length)
    i = 0
    while i < len(trip.cum) - 2 and trip.cum[i + 1] < d:
        i += 1
    (ax, ay), (bx, by) = trip.points[i], trip.points[i + 1]
    t = (d - trip.cum[i]) / ((trip.cum[i + 1] - trip.cum[i]) or 1.0)
    yaw = math.atan2(by - ay, bx - ax) if (ax, ay) != (bx, by) else 0.0
    return ax + (bx - ax) * t, ay + (by - ay) * t, yaw, trip.lanes[i]


class LaneRoutes:
    """Route estimates (seconds) along the lane graph, for dispatch ETAs."""

    def __init__(self, graph: RoadGraph, speed_mps: float) -> None:
        if speed_mps <= 0:
            raise ValueError('speed_mps must be positive')
        self.graph, self.speed = graph, speed_mps

    @property
    def map_frame(self) -> tuple[str, str]:
        """Identify the metre frame used by this lane graph and its vehicles."""
        return self.graph.map_id, self.graph.version

    def from_pose(self, x_m: float, y_m: float, place_key: str) -> float | None:
        if place_key not in self.graph.places:
            return None
        try:
            return (
                plan_trip(self.graph, (x_m, y_m, None), place_key).length / self.speed
            )
        except (ValueError, LookupError):
            return None

    def between(self, from_key: str, to_key: str) -> float | None:
        start = self.graph.places.get(from_key)
        if start is None:
            return None
        return self.from_pose(start[0][0], start[0][1], to_key)
