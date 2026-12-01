"""Regression cases for dense path order on loops and intersecting branches."""

import json
import math

import numpy as np
import pytest

from amode_manual_trial.graph import LaneGraph, Route
from amode_manual_trial.path_checks import validate_dense_path


def make_graph(tmp_path, coordinates):
    nodes = [
        {'id': i, 'x': x, 'y': y, 'yaw': 0.0, 'goal_allowed': True}
        for i, (x, y) in enumerate(coordinates)
    ]
    edges = [
        {'id': 10 + i, 'start': i, 'end': i + 1, 'cost': 1.0}
        for i in range(len(nodes) - 1)
    ]
    path = tmp_path / 'graph.json'
    path.write_text(json.dumps({'frame': 'odom', 'nodes': nodes, 'edges': edges}))
    graph = LaneGraph(path)
    return graph, graph.route(0, len(nodes) - 1)


def test_complete_loop_with_repeated_xy_is_accepted(tmp_path):
    graph, route = make_graph(
        tmp_path,
        [
            (0, 0),
            (0.1, 0),
            (0.1, 0.1),
            (0, 0.1),
            (0, 0),
            (0.1, 0),
        ],
    )
    poses = graph.interpolate(route, 0.005)
    # The final orientation must follow the final edge, as Route Server does.
    validate_dense_path(graph, route, poses)


def test_skipping_loop_to_same_xy_endpoint_is_rejected(tmp_path):
    graph, route = make_graph(
        tmp_path,
        [
            (0, 0),
            (0.1, 0),
            (0.1, 0.1),
            (0, 0.1),
            (0, 0),
            (0.1, 0),
        ],
    )
    skipped = graph.interpolate(Route((0, 1), (10,), 1.0), 0.005)
    with pytest.raises(ValueError, match='omitted'):
        validate_dense_path(graph, route, skipped)


def test_dense_shortcut_across_corner_is_rejected(tmp_path):
    graph, route = make_graph(tmp_path, [(0, 0), (0.1, 0), (0.1, 0.1)])
    t = np.linspace(0.0, 0.1, 40)
    shortcut = np.c_[t, t, np.full(len(t), math.pi / 4)]
    with pytest.raises(ValueError, match='leaves'):
        validate_dense_path(graph, route, shortcut)


def test_wrong_crossing_branch_is_rejected(tmp_path):
    graph, route = make_graph(
        tmp_path,
        [
            (0, 0),
            (0.1, 0.1),
            (0, 0.1),
            (0.1, 0),
        ],
    )
    poses = graph.interpolate(route, 0.0025)
    crossing = np.flatnonzero(
        np.linalg.norm(poses[:, :2] - [0.05, 0.05], axis=1) < 0.002
    )
    shortcut = np.vstack([poses[: crossing[0]], poses[crossing[-1] :]])
    with pytest.raises(ValueError, match='leaves'):
        validate_dense_path(graph, route, shortcut)


def test_reverse_progress_is_rejected_even_with_forward_heading(tmp_path):
    graph, route = make_graph(tmp_path, [(0, 0), (0.1, 0)])
    poses = graph.interpolate(route, 0.005)
    backwards = np.vstack([poses[:10], poses[3:9][::-1], poses[9:]])
    with pytest.raises(ValueError, match='leaves|discontinuity'):
        validate_dense_path(graph, route, backwards)


def test_large_step_and_nonfinite_pose_are_rejected(tmp_path):
    graph, route = make_graph(tmp_path, [(0, 0), (0.1, 0)])
    poses = graph.interpolate(route, 0.005)
    with pytest.raises(ValueError, match='step'):
        validate_dense_path(graph, route, poses[::2])
    poses[5, 0] = math.nan
    with pytest.raises(ValueError, match='nonfinite'):
        validate_dense_path(graph, route, poses)


def test_opposite_path_heading_is_rejected(tmp_path):
    graph, route = make_graph(tmp_path, [(0, 0), (0.1, 0)])
    poses = graph.interpolate(route, 0.005)
    poses[:, 2] = math.pi
    with pytest.raises(ValueError, match='orientation'):
        validate_dense_path(graph, route, poses)
