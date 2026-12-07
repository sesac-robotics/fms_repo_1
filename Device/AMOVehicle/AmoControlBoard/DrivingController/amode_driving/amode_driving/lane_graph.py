"""Lane-centreline graph planning with no ROS dependency."""

import heapq
import json
import math
from dataclasses import dataclass
from pathlib import Path

Point = tuple[float, float]
# (start, end, lane_change) or (start, end, lane_change, cost from the file)
Edge = tuple[int, int, bool] | tuple[int, int, bool, float | None]
MIN_EDGE_M = 0.002  # Shorter edges are duplicate nodes and are never snapped to.


@dataclass(frozen=True)
class Snap:
    """A pose projected onto a lane edge."""

    distance_m: float
    point: Point
    start: int
    end: int
    fraction: float


def heading_diff(a: float, b: float) -> float:
    """Return the absolute wrapped difference of two headings in radians."""
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi)


def project(p: Point, a: Point, b: Point) -> tuple[Point, float, float, float]:
    """Project p onto segment a-b; return point, fraction, distance and heading."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length_sq = dx * dx + dy * dy
    t = 0.0
    if length_sq > 0:
        t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length_sq
        t = max(0.0, min(1.0, t))
    q = (a[0] + t * dx, a[1] + t * dy)
    return q, t, math.dist(p, q), math.atan2(dy, dx)


class LaneGraph:
    """Directed lane graph read from a Nav2 Route Server GeoJSON file."""

    def __init__(
        self,
        nodes: dict[int, Point],
        edges: list[Edge],
        lane_change_penalty_m: float = 0.30,
    ) -> None:
        self.nodes = nodes
        self.adjacency: dict[int, list[tuple[int, float]]] = {}
        self.lane_edges: list[tuple[int, int]] = []
        self.lane_change_count = 0
        for start, end, lane_change, *rest in edges:
            given = rest[0] if rest else None
            length = math.dist(nodes[start], nodes[end])
            cost = length + (lane_change_penalty_m if lane_change else 0.0)
            if given is not None:  # File cost wins (seconds in all_lanes).
                cost = given
            self.adjacency.setdefault(start, []).append((end, cost))
            if lane_change:
                self.lane_change_count += 1
            elif length >= MIN_EDGE_M:
                self.lane_edges.append((start, end))
        self.edge_count = len(edges)

    @classmethod
    def from_geojson(
        cls, path: Path, reverse: bool, lane_change_penalty_m: float = 0.30
    ) -> 'LaneGraph':
        """Load nodes and edges; reverse flips every edge direction."""
        features = json.loads(path.read_text())['features']
        nodes: dict[int, Point] = {}
        edges: list[Edge] = []
        for feature in features:
            props = feature.get('properties', {})
            if feature['geometry']['type'] == 'Point':
                x, y = feature['geometry']['coordinates'][:2]
                nodes[props['id']] = (x, y)
            elif 'startid' in props:
                start, end = props['startid'], props['endid']
                if reverse:
                    start, end = end, start
                meta = props.get('metadata', {})
                change = bool(meta.get('lane_change', False))
                change = change or str(meta.get('kind', '')).startswith('lane_change')
                cost = props.get('cost')
                given = float(cost) if cost is not None else None
                edges.append((start, end, change, given))
        return cls(nodes, edges, lane_change_penalty_m)

    def snap(
        self, p: Point, heading: float, max_dist_m: float, tol_rad: float
    ) -> Snap | None:
        """Snap p to the nearest lane edge whose direction matches heading."""
        best: Snap | None = None
        for start, end in self.lane_edges:
            q, t, d, h = project(p, self.nodes[start], self.nodes[end])
            if d > max_dist_m or heading_diff(h, heading) > tol_rad:
                continue
            if best is None or d < best.distance_m:
                best = Snap(d, q, start, end, t)
        return best

    def shortest_path(self, source: int, target: int) -> list[int] | None:
        """Return node ids from source to target with Dijkstra, or None."""
        dist = {source: 0.0}
        prev: dict[int, int] = {}
        queue = [(0.0, source)]
        while queue:
            cost, node = heapq.heappop(queue)
            if node == target:
                break
            if cost > dist[node]:
                continue
            for nxt, weight in self.adjacency.get(node, []):
                if cost + weight < dist.get(nxt, math.inf):
                    dist[nxt], prev[nxt] = cost + weight, node
                    heapq.heappush(queue, (cost + weight, nxt))
        if target not in dist:
            return None
        route = [target]
        while route[-1] != source:
            route.append(prev[route[-1]])
        return route[::-1]

    def plan(self, robot: Point, start: Snap, goal: Snap) -> list[Point] | None:
        """Build robot -> start snap -> lane nodes -> goal snap, or None."""
        same_edge = (start.start, start.end) == (goal.start, goal.end)
        if same_edge and goal.fraction >= start.fraction:
            middle: list[Point] = []
        else:
            route = self.shortest_path(start.end, goal.start)
            if route is None:
                return None
            middle = [self.nodes[n] for n in route]
        return [robot, start.point, *middle, goal.point]


def densify(points: list[Point], step_m: float) -> list[Point]:
    """Resample a polyline at about step_m, dropping duplicate points."""
    out = [points[0]]
    for a, b in zip(points, points[1:], strict=False):
        length = math.dist(a, b)
        if length < MIN_EDGE_M:
            continue
        n = max(1, int(length / step_m))
        for i in range(1, n + 1):
            out.append((a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n))
    return out


def path_length(points: list[Point]) -> float:
    """Return the polyline length in metres."""
    return sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False))


def headings(points: list[Point]) -> list[float]:
    """Return a heading per point; the last point keeps the previous one."""
    result: list[float] = []
    th = 0.0
    for i, (x, y) in enumerate(points):
        if i + 1 < len(points):
            th = math.atan2(points[i + 1][1] - y, points[i + 1][0] - x)
        result.append(th)
    return result


def cross_track(
    p: Point, path: list[Point], hint: int, window: int = 40
) -> tuple[float, int]:
    """Distance from p to path near segment hint; return distance and segment."""
    best, best_i = math.inf, hint
    for i in range(max(0, hint - 5), min(len(path) - 1, hint + window)):
        d = project(p, path[i], path[i + 1])[2]
        if d < best:
            best, best_i = d, i
    return best, best_i
