"""Select an existing directed route from manually supplied display coordinates."""

import numpy as np

from .graph import LaneGraph, Route


def select_route(graph: LaneGraph, pose: np.ndarray, goal: np.ndarray) -> Route:
    """Snap to existing nodes only; add no entry nodes, segments or trial gates."""
    pose, goal = np.asarray(pose, dtype=float), np.asarray(goal, dtype=float)
    if pose.shape != (3,) or goal.shape != (2,):
        raise ValueError('Initial pose and goal must contain x/y/yaw and x/y')
    if not np.isfinite(pose).all() or not np.isfinite(goal).all():
        raise ValueError('Initial pose and goal must be finite')
    distance = np.linalg.norm(graph.points - pose[:2], axis=1)
    candidates = np.flatnonzero(distance <= distance.min() + 1e-6)
    delta = graph.yaw[candidates] - pose[2]
    heading = np.abs(np.arctan2(np.sin(delta), np.cos(delta)))
    start = int(graph.ids[candidates[int(np.argmin(heading))]])
    goal_distance = np.linalg.norm(graph.points - goal, axis=1)
    routes = []
    for index in np.flatnonzero(goal_distance <= goal_distance.min() + 0.001):
        try:
            routes.append(graph.route(start, int(graph.ids[index])))
        except ValueError:
            continue
    if not routes:
        raise ValueError('No existing directed route reaches the clicked destination')
    return min(routes, key=lambda route: route.cost)
