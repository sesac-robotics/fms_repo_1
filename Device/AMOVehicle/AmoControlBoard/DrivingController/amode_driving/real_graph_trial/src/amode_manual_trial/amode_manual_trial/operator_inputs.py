"""Validate manually supplied drawing poses and stopping destinations."""

from typing import Any

import numpy as np


def initial_pose(command: dict, graph: Any, mask: Any) -> np.ndarray:
    pose = np.array([command['x'], command['y'], command['yaw']])
    if getattr(graph, 'direct_trial', False):
        return pose
    graph.nearest_start(pose)
    if not mask.footprint_clear(pose[None, :]):
        raise ValueError('Initial footprint is outside the drawing road')
    return pose


def destination(
    command: dict, graph: Any, mask: Any, pose: np.ndarray
) -> tuple[np.ndarray, bool]:
    goal = np.array([command['x'], command['y']])
    if getattr(graph, 'direct_trial', False):
        return goal, False
    if not mask.contains(goal[None, :]).all():
        raise ValueError('Goal must be inside the drawing road')
    goal_id = graph.snap_goal(goal)
    node = graph.nodes[goal_id]
    arrived = np.linalg.norm(np.array([node['x'], node['y']]) - pose[:2]) <= 0.02
    return goal, bool(arrived)
