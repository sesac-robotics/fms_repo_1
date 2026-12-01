"""Tests for the ROS-free lane graph planner."""

import json
import math
from pathlib import Path

from amode_driving.lane_graph import LaneGraph, cross_track, densify, headings

# Two parallel eastbound lanes 0.19 m apart, joined by one lane-change edge.
NODES = {
    0: (0.0, 0.0),
    1: (0.5, 0.0),
    2: (1.0, 0.0),
    3: (0.0, 0.19),
    4: (0.6, 0.19),
    5: (1.0, 0.19),
}
EDGES = [(0, 1, False), (1, 2, False), (3, 4, False), (4, 5, False), (1, 4, True)]


def make_graph() -> LaneGraph:
    return LaneGraph(NODES, EDGES)


def test_counts_lane_and_lane_change_edges() -> None:
    g = make_graph()
    assert g.edge_count == 5
    assert g.lane_change_count == 1
    assert len(g.lane_edges) == 4


def test_snap_respects_heading() -> None:
    g = make_graph()
    east = g.snap((0.2, 0.03), 0.0, 0.10, math.radians(60))
    assert east is not None and (east.start, east.end) == (0, 1)
    assert math.isclose(east.distance_m, 0.03)
    assert g.snap((0.2, 0.03), math.pi, 0.10, math.radians(60)) is None


def test_snap_respects_distance() -> None:
    assert make_graph().snap((0.2, 0.5), 0.0, 0.10, math.radians(60)) is None


def test_plan_keeps_lane_without_change() -> None:
    g = make_graph()
    start = g.snap((0.1, 0.0), 0.0, 0.10, 1.0)
    goal = g.snap((0.9, 0.0), 0.0, 0.15, 1.0)
    assert start is not None and goal is not None
    points = g.plan((0.1, 0.0), start, goal)
    assert points is not None
    assert all(abs(y) < 1e-9 for _, y in points)


def test_plan_uses_lane_change_when_needed() -> None:
    g = make_graph()
    start = g.snap((0.1, 0.0), 0.0, 0.10, 1.0)
    goal = g.snap((0.95, 0.19), 0.0, 0.15, 1.0)
    assert start is not None and goal is not None
    assert g.shortest_path(start.end, goal.start) == [1, 4]
    assert g.plan((0.1, 0.0), start, goal) is not None


def test_no_route_against_one_way() -> None:
    assert make_graph().shortest_path(2, 0) is None


def test_densify_and_headings() -> None:
    pts = densify([(0.0, 0.0), (0.0, 0.0), (0.1, 0.0)], 0.02)
    assert len(pts) == 6 and pts[-1] == (0.1, 0.0)
    assert headings(pts)[-1] == 0.0


def test_cross_track() -> None:
    path = densify([(0.0, 0.0), (1.0, 0.0)], 0.1)
    d, _ = cross_track((0.45, 0.03), path, 0)
    assert math.isclose(d, 0.03)


def test_from_geojson_reverse(tmp_path: Path) -> None:
    features = [
        {'geometry': {'type': 'Point', 'coordinates': [0, 0]}, 'properties': {'id': 0}},
        {'geometry': {'type': 'Point', 'coordinates': [1, 0]}, 'properties': {'id': 1}},
        {
            'geometry': {'type': 'MultiLineString', 'coordinates': []},
            'properties': {'id': 2, 'startid': 0, 'endid': 1, 'metadata': {}},
        },
    ]
    path = tmp_path / 'g.geojson'
    path.write_text(json.dumps({'type': 'FeatureCollection', 'features': features}))
    assert LaneGraph.from_geojson(path, reverse=False).shortest_path(0, 1) == [0, 1]
    assert LaneGraph.from_geojson(path, reverse=True).shortest_path(1, 0) == [1, 0]
