"""Validate server results against published direction, cost and road geometry."""

import math
from pathlib import Path
from typing import Any

import numpy as np
from geometry_msgs.msg import PoseStamped

from .graph import LaneGraph, Route
from .runtime_graph import write_runtime_geojson


class PlanEngine:
    def __init__(self, graph: LaneGraph, mask: Any, maps: Path, runtime: Path) -> None:
        self.graph, self.mask = graph, mask
        self.source = maps / 'all_lanes_drawing_odom.geojson'
        self.runtime = runtime
        self.expected = None
        self.goal_id = None

    def prepare(self, pose: np.ndarray, goal: np.ndarray, blocked: set[int]) -> int:
        if getattr(self.graph, 'direct_trial', False):
            from .direct_plan import select_route

            self.expected = select_route(self.graph, pose, goal)
            self.goal_id = self.expected.node_ids[-1]
            write_runtime_geojson(self.source, self.runtime, set(), frame='track_map')
            return self.expected.node_ids[0]
        if not self.mask.contains(np.asarray([goal])).all():
            raise ValueError('Select a stopping destination inside the road')
        start = self.graph.nearest_start(pose)
        delta = (
            np.array([self.graph.nodes[start]['x'], self.graph.nodes[start]['y']])
            - pose[:2]
        )
        bearing_error = math.atan2(delta[1], delta[0]) - pose[2]
        if (
            np.linalg.norm(delta) > 0.002
            and abs(math.atan2(math.sin(bearing_error), math.cos(bearing_error))) > 0.65
        ):
            candidates = []
            for node_id, node in self.graph.nodes.items():
                delta = np.array([node['x'], node['y']]) - pose[:2]
                distance = float(np.linalg.norm(delta))
                error = math.atan2(delta[1], delta[0]) - pose[2]
                heading = node['yaw'] - pose[2]
                if (
                    0.002 < distance <= 0.05
                    and abs(math.atan2(math.sin(error), math.cos(error))) <= 0.65
                    and abs(math.atan2(math.sin(heading), math.cos(heading))) <= 0.65
                ):
                    candidates.append((distance, node_id))
            if not candidates:
                raise ValueError('No forward lane join matches the actual heading')
            start = min(candidates)[1]
        self.goal_id = self.graph.snap_goal(goal)
        self.expected = self.graph.route(start, self.goal_id, blocked)
        if not self.expected.edge_ids:
            raise ValueError('Destination is already at the selected start node')
        write_runtime_geojson(self.source, self.runtime, blocked, frame='track_map')
        return start

    def validate(self, result: Any, blocked: set[int], pose: np.ndarray) -> Route:
        ids = tuple(int(n.nodeid) for n in result.route.nodes)
        edges = tuple(int(e.edgeid) for e in result.route.edges)
        if not ids or ids[0] != self.expected.node_ids[0] or ids[-1] != self.goal_id:
            raise ValueError('Route Server returned different endpoints')
        cost = sum(self.graph.edges[e]['cost'] for e in edges)
        route = Route(ids, edges, cost)
        self.graph.validate_route(route, blocked)
        if (
            abs(cost - self.expected.cost) > 0.01
            or abs(float(result.route.route_cost) - cost) > 0.01
        ):
            raise ValueError('Route Server changed the published minimum-cost policy')
        path = result.path
        if path.header.frame_id != 'track_map' or len(path.poses) < 2:
            raise ValueError('Unexpected route path frame or empty path')
        points = []
        for entry in path.poses:
            p, q = entry.pose.position, entry.pose.orientation
            if not entry.header.frame_id:
                entry.header = path.header
            norm = q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w
            if entry.header.frame_id != 'track_map' or not 0.99 <= norm <= 1.01:
                raise ValueError('Invalid path pose frame or quaternion')
            points.append([p.x, p.y, 2 * math.atan2(q.z, q.w)])
        points = np.asarray(points)
        if not np.isfinite(points).all():
            raise ValueError('Nonfinite path from Route Server')
        from .path_checks import validate_dense_path

        validate_dense_path(self.graph, route, points)
        if getattr(self.graph, 'direct_trial', False):
            return route
        if np.linalg.norm(
            points[0, :2] - pose[:2]
        ) > 0.05 or not self.mask.footprint_clear(points):
            raise ValueError('Route cannot join safely or crosses the road envelope')
        # A short, checked initial join starts at the robot rather than teleporting
        # the RPP path to the nearest node. Larger off-lane merging is not enabled.
        distance = float(np.linalg.norm(points[0, :2] - pose[:2]))
        delta = points[0, :2] - pose[:2]
        bearing = math.atan2(delta[1], delta[0]) - pose[2]
        heading = points[0, 2] - pose[2]
        if abs(math.atan2(math.sin(heading), math.cos(heading))) > 0.65 or (
            distance > 0.002
            and abs(math.atan2(math.sin(bearing), math.cos(bearing))) > 0.65
        ):
            raise ValueError('Robot moved past or turned away from the planned start')
        if distance > 0.002:
            count = max(2, math.ceil(distance / 0.005) + 1)
            heading_delta = math.atan2(
                math.sin(points[0, 2] - pose[2]), math.cos(points[0, 2] - pose[2])
            )
            join = np.column_stack(
                [
                    np.linspace(pose[0], points[0, 0], count),
                    np.linspace(pose[1], points[0, 1], count),
                    pose[2] + np.linspace(0, heading_delta, count),
                ]
            )
            if not self.mask.footprint_clear(join):
                raise ValueError('Initial lane join crosses the road envelope')
            prefix = []
            for x, y, yaw in join[:-1]:
                item = PoseStamped()
                item.header = path.header
                item.pose.position.x, item.pose.position.y = float(x), float(y)
                item.pose.orientation.z = math.sin(yaw / 2)
                item.pose.orientation.w = math.cos(yaw / 2)
                prefix.append(item)
            path.poses = prefix + list(path.poses)
        return route
