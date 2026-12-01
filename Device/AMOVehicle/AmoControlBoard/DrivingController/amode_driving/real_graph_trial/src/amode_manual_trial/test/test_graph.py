"""Graph direction/cost contracts and selected published-map routes."""

import json
import math
import os
from pathlib import Path

import numpy as np
import pytest

from amode_manual_trial.geometry import RoadMask, blocked_edges
from amode_manual_trial.graph import LaneGraph, Route
from amode_manual_trial.runtime_graph import write_runtime_geojson

MAP = Path(
    os.environ.get(
        'AMODE_TRIAL_MAP',
        Path(__file__).resolve().parents[3] / 'maps' / 'amode_20261201',
    )
)


@pytest.fixture
def small_graph(tmp_path):
    nodes = [
        {'id': i, 'x': x, 'y': y, 'yaw': 0.0, 'goal_allowed': i != 2}
        for i, (x, y) in enumerate([(0, 0), (1, 0), (1, 1), (2, 0)])
    ]
    edges = [
        {'id': i, 'start': a, 'end': b, 'cost': cost}
        for i, a, b, cost in [
            (10, 0, 1, 7),
            (11, 1, 3, 8),
            (12, 0, 2, 1),
            (13, 2, 3, 2),
        ]
    ]
    path = tmp_path / 'graph.json'
    path.write_text(json.dumps({'frame': 'odom', 'nodes': nodes, 'edges': edges}))
    return LaneGraph(path)


def test_published_costs_and_blocked_reroute_are_preserved(small_graph):
    first = small_graph.route(0, 3)
    assert first == Route((0, 2, 3), (12, 13), 3.0)
    assert small_graph.route(0, 3, {12}) == Route((0, 1, 3), (10, 11), 15.0)
    with pytest.raises(ValueError, match='No directed route'):
        small_graph.route(3, 0)
    with pytest.raises(ValueError, match='No directed route'):
        small_graph.route(0, 3, {10, 12})


def test_wrong_heading_and_far_start_have_no_fallback(small_graph):
    assert small_graph.nearest_start([0, 0, 0]) == 0
    with pytest.raises(ValueError, match='matches'):
        small_graph.nearest_start([0, 0, math.pi])
    with pytest.raises(ValueError, match='matches'):
        small_graph.nearest_start([0.051, 0, 0])
    assert small_graph.snap_goal([1, 0]) == 1
    with pytest.raises(ValueError, match='too far'):
        small_graph.snap_goal([1, 1])


def test_full_route_validation_and_interpolation(small_graph):
    with pytest.raises(ValueError, match='direction'):
        small_graph.validate_route(Route((1, 0), (10,), 7))
    with pytest.raises(ValueError, match='cost'):
        small_graph.validate_route(Route((0, 1, 3), (10, 11), 2))
    with pytest.raises(ValueError, match='blocked'):
        small_graph.validate_route(Route((0, 1), (10,), 7), {10})
    points = small_graph.interpolate(small_graph.route(0, 3), step=0.02)
    assert np.isfinite(points).all()
    assert np.max(np.linalg.norm(np.diff(points[:, :2], axis=0), axis=1)) <= 0.020001
    assert points[0, :2] == pytest.approx([0, 0])
    assert points[-1, :2] == pytest.approx([2, 0])


def test_unrestricted_goals_require_explicit_opt_in(small_graph, tmp_path):
    assert small_graph.allow_unrestricted_goals is False
    with pytest.raises(ValueError, match='too far'):
        small_graph.snap_goal([1, 1])
    assert small_graph.snap_goal([1, 1], allow_unrestricted=True) == 2
    trial = LaneGraph(tmp_path / 'graph.json', allow_unrestricted_goals=True)
    assert trial.snap_goal([1, 1]) == 2
    with pytest.raises(ValueError, match='too far'):
        trial.snap_goal([1, 1], allow_unrestricted=False)
    assert trial.edges == small_graph.edges
    assert trial.route(0, 2).edge_ids == (12,)
    with pytest.raises(ValueError, match='No directed route'):
        trial.route(3, 2)
    with pytest.raises(ValueError, match='No directed route'):
        trial.route(0, 2, {12})


def test_obstacle_blocks_middle_of_segment(small_graph):
    closed = blocked_edges(small_graph.nodes, small_graph.edges, [[0.5, 0.02]])
    assert 10 in closed
    assert 11 not in closed
    assert small_graph.route(0, 3, closed).edge_ids == (12, 13)


def test_runtime_graph_preserves_source_and_costs(tmp_path):
    source = MAP / 'all_lanes_drawing_odom.geojson'
    original = source.read_bytes()
    graph = LaneGraph(MAP / 'all_lanes_drawing_odom.json')
    blocked = {next(iter(graph.edges))}
    output = tmp_path / 'runtime.geojson'
    write_runtime_geojson(source, output, blocked)
    result = json.loads(output.read_text())
    nodes = [f for f in result['features'] if 'startid' not in f['properties']]
    edges = [
        f['properties'] for f in result['features'] if 'startid' in f['properties']
    ]
    assert len(nodes) == 3699 and len(edges) == 3720
    assert all(f['properties']['frame'] == 'track_map' for f in nodes)
    assert {e['id'] for e in edges} == set(graph.edges) - blocked
    assert all(e['cost'] == graph.edges[e['id']]['cost'] for e in edges)
    assert all(e['overridable'] is False for e in edges)
    assert source.read_bytes() == original


@pytest.mark.parametrize(
    ('start', 'goal'),
    [
        ([0.3, 1.005, 0], [2.0, 1.405]),
        ([0.3, 0.805, 0], [2.0, 0.805]),
        ([2.1, 1.205, math.pi], [0.4, 1.205]),
    ],
)
def test_published_sample_routes_fit_declared_footprint(start, goal):
    graph = LaneGraph(MAP / 'all_lanes_drawing_odom.json')
    assert len(graph.nodes) == 3699 and len(graph.edges) == 3721
    route = graph.route(graph.nearest_start(start), graph.snap_goal(goal))
    poses = graph.interpolate(route, step=0.005)
    mask = RoadMask(MAP / 'road_mask.png')
    assert mask.footprint_clear(poses)
