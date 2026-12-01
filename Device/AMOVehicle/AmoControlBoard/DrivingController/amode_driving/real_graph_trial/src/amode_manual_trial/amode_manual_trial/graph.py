"""Directed, cost-preserving graph operations without ROS or simulator imports."""

import heapq
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .runtime_graph import validate_source_graph


@dataclass(frozen=True)
class Route:
    node_ids: tuple[int, ...]
    edge_ids: tuple[int, ...]
    cost: float


class LaneGraph:
    """Read the published sidecar; keep original direction, IDs and time costs."""

    def __init__(
        self,
        json_path: str | Path,
        geojson_path: str | Path | None = None,
        *,
        allow_unrestricted_goals: bool = False,
    ) -> None:
        if not isinstance(allow_unrestricted_goals, bool):
            raise ValueError('Unrestricted-goal selection must be a boolean')
        self.allow_unrestricted_goals = allow_unrestricted_goals
        json_path = Path(json_path)
        self.data = json.loads(json_path.read_text())
        self.source_frame = self.data['frame']
        raw_nodes, raw_edges = self.data['nodes'], self.data['edges']
        self.nodes = {int(node['id']): node for node in raw_nodes}
        self.edges = {int(edge['id']): edge for edge in raw_edges}
        if len(self.nodes) != len(raw_nodes) or len(self.edges) != len(raw_edges):
            raise ValueError('Duplicate graph IDs')
        self.ids = np.array(list(self.nodes), dtype=int)
        self.points = np.array([[n['x'], n['y']] for n in self.nodes.values()])
        self.yaw = np.array([n['yaw'] for n in self.nodes.values()])
        if not len(self.ids) or not np.isfinite(self.points).all():
            raise ValueError('Missing or nonfinite graph positions')
        if not np.isfinite(self.yaw).all():
            raise ValueError('Nonfinite graph headings')
        self.adj = {node_id: [] for node_id in self.nodes}
        for edge in self.edges.values():
            a, b = edge['start'], edge['end']
            if a not in self.nodes or b not in self.nodes:
                raise ValueError('Unknown edge endpoint')
            if not math.isfinite(edge['cost']) or edge['cost'] < 0:
                raise ValueError('Invalid graph cost')
            if np.linalg.norm(self._xy(b) - self._xy(a)) < 1e-9:
                raise ValueError('Zero-length graph edge')
            self.adj[a].append(edge)
        source = (
            Path(geojson_path) if geojson_path else json_path.with_suffix('.geojson')
        )
        if geojson_path is not None or source.exists():
            validate_source_graph(self.data, source)

    def _xy(self, node_id: int) -> np.ndarray:
        node = self.nodes[node_id]
        return np.array([node['x'], node['y']], dtype=float)

    def nearest_start(
        self,
        pose: np.ndarray,
        max_distance: float = 0.05,
        max_heading: float = 0.65,
    ) -> int:
        pose = np.asarray(pose, dtype=float)
        if pose.shape != (3,) or not np.isfinite(pose).all():
            raise ValueError('A finite x/y/yaw initial pose is required')
        distance = np.linalg.norm(self.points - pose[:2], axis=1)
        delta = self.yaw - pose[2]
        heading = np.abs(np.arctan2(np.sin(delta), np.cos(delta)))
        keep = (distance <= max_distance) & (heading <= max_heading)
        if not keep.any():
            raise ValueError('No nearby lane matches the current direction')
        candidates = np.flatnonzero(keep)
        best = candidates[np.argmin(distance[keep] + 0.015 * heading[keep])]
        return int(self.ids[best])

    def snap_goal(
        self,
        xy: np.ndarray,
        max_distance: float = 0.115,
        *,
        allow_unrestricted: bool | None = None,
    ) -> int:
        """Use the instance's explicit trial policy unless overridden per call."""
        xy = np.asarray(xy, dtype=float)
        if xy.shape != (2,) or not np.isfinite(xy).all():
            raise ValueError('A finite x/y goal is required')
        unrestricted = (
            self.allow_unrestricted_goals
            if allow_unrestricted is None
            else allow_unrestricted
        )
        allowed = np.array([n['goal_allowed'] for n in self.nodes.values()])
        if unrestricted:
            allowed[:] = True
        candidates = np.flatnonzero(allowed)
        if not len(candidates):
            raise ValueError('No permitted stopping destinations')
        distance = np.linalg.norm(self.points[candidates] - xy, axis=1)
        best = int(np.argmin(distance))
        if distance[best] > max_distance:
            raise ValueError('Goal is too far from a permitted stopping lane')
        return int(self.ids[candidates[best]])

    def route(
        self,
        start: int,
        goal: int,
        blocked_edges: set[int] | tuple = (),
    ) -> Route:
        if start not in self.nodes or goal not in self.nodes:
            raise ValueError('Unknown start or goal')
        blocked = set(blocked_edges)
        costs, previous, queue = {start: 0.0}, {}, [(0.0, start)]
        while queue:
            cost, current = heapq.heappop(queue)
            if cost > costs[current]:
                continue
            if current == goal:
                nodes, edges = [goal], []
                while nodes[-1] != start:
                    edge = previous[nodes[-1]]
                    edges.append(edge['id'])
                    nodes.append(edge['start'])
                result = Route(tuple(reversed(nodes)), tuple(reversed(edges)), cost)
                self.validate_route(result, blocked)
                return result
            for edge in self.adj[current]:
                candidate, target = cost + edge['cost'], edge['end']
                if edge['id'] not in blocked and candidate < costs.get(
                    target,
                    math.inf,
                ):
                    costs[target], previous[target] = candidate, edge
                    heapq.heappush(queue, (candidate, target))
        raise ValueError('No directed route avoids the blocked edges')

    def validate_route(
        self,
        route: Route,
        blocked_edges: set[int] | tuple = (),
    ) -> None:
        if not route.node_ids or len(route.edge_ids) != len(route.node_ids) - 1:
            raise ValueError('Route node/edge count mismatch')
        if any(node_id not in self.nodes for node_id in route.node_ids):
            raise ValueError('Route contains an unknown node')
        blocked, cost = set(blocked_edges), 0.0
        for a, b, edge_id in zip(
            route.node_ids[:-1],
            route.node_ids[1:],
            route.edge_ids,
            strict=True,
        ):
            edge = self.edges.get(edge_id)
            if edge is None or edge_id in blocked:
                raise ValueError('Route uses an absent or blocked edge')
            if edge['start'] != a or edge['end'] != b:
                raise ValueError('Route violates an edge direction')
            cost += edge['cost']
        if not math.isfinite(route.cost) or not math.isclose(
            cost,
            route.cost,
            rel_tol=1e-7,
            abs_tol=1e-8,
        ):
            raise ValueError('Route cost does not match published edge costs')

    def interpolate(self, route: Route, step: float = 0.01) -> np.ndarray:
        self.validate_route(route)
        if not math.isfinite(step) or step <= 0:
            raise ValueError('Interpolation step must be positive')
        poses = []
        for a, b in zip(route.node_ids[:-1], route.node_ids[1:], strict=True):
            origin, target = self._xy(a), self._xy(b)
            delta = target - origin
            count = max(1, math.ceil(float(np.linalg.norm(delta)) / step))
            heading = math.atan2(delta[1], delta[0])
            poses.extend([*(origin + delta * k / count), heading] for k in range(count))
        last = self.nodes[route.node_ids[-1]]
        poses.append([last['x'], last['y'], last['yaw']])
        return np.asarray(poses, dtype=float)
