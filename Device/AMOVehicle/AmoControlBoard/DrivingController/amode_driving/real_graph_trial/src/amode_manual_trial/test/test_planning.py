"""Acceptance-time obstacle and initial-join regressions without a ROS node."""

import math
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import Path as PathMessage

from amode_manual_trial.geometry import RoadMask
from amode_manual_trial.graph import LaneGraph
from amode_manual_trial.planning import PlanEngine
from amode_manual_trial.session import TrialSession

MAP = Path(
    os.environ.get(
        'AMODE_TRIAL_MAP',
        Path(__file__).resolve().parents[3] / 'maps' / 'amode_20261201',
    )
)


@pytest.fixture
def prepared(tmp_path: Path) -> SimpleNamespace:
    graph = LaneGraph(MAP / 'all_lanes_drawing_odom.json')
    engine = PlanEngine(
        graph, RoadMask(MAP / 'road_mask.png'), MAP, tmp_path / 'runtime.geojson'
    )
    initial = np.array([0.4003, 0.805, 0.0])
    goal = np.array([0.6503, 0.805])
    engine.prepare(initial, goal, set())
    expected = engine.expected
    path = PathMessage()
    path.header.frame_id = 'track_map'
    for x, y, yaw in graph.interpolate(expected, 0.005):
        pose = PoseStamped()
        pose.header.frame_id = 'track_map'
        pose.pose.position.x, pose.pose.position.y = float(x), float(y)
        pose.pose.orientation.z = math.sin(yaw / 2)
        pose.pose.orientation.w = math.cos(yaw / 2)
        path.poses.append(pose)
    result = SimpleNamespace(
        path=path,
        route=SimpleNamespace(
            nodes=[SimpleNamespace(nodeid=i) for i in expected.node_ids],
            edges=[SimpleNamespace(edgeid=i) for i in expected.edge_ids],
            route_cost=expected.cost,
        ),
    )
    return SimpleNamespace(
        graph=graph,
        engine=engine,
        initial=initial,
        goal=goal,
        result=result,
        route=expected,
    )


def test_stationary_straight_route_remains_valid(prepared: SimpleNamespace) -> None:
    route = prepared.engine.validate(prepared.result, set(), prepared.initial)
    assert route.node_ids == prepared.route.node_ids
    assert route.edge_ids == prepared.route.edge_ids
    assert route.cost == pytest.approx(prepared.route.cost)


def test_empty_pose_frames_inherit_the_path_header(prepared: SimpleNamespace) -> None:
    for entry in prepared.result.path.poses:
        entry.header.frame_id = ''
    route = prepared.engine.validate(prepared.result, set(), prepared.initial)
    assert route.node_ids == prepared.route.node_ids
    assert all(
        entry.header.frame_id == 'track_map' for entry in prepared.result.path.poses
    )


def test_coasting_past_planned_start_does_not_create_reverse_join(
    prepared: SimpleNamespace,
) -> None:
    current = prepared.initial + np.array([0.02, 0.0, 0.0])
    previous_length = len(prepared.result.path.poses)
    with pytest.raises(ValueError, match='moved past|turned away'):
        prepared.engine.validate(prepared.result, set(), current)
    assert len(prepared.result.path.poses) == previous_length


def test_turning_during_compute_requires_fresh_plan(
    prepared: SimpleNamespace,
) -> None:
    current = prepared.initial + np.array([0.0, 0.0, math.pi / 2])
    with pytest.raises(ValueError, match='moved past|turned away'):
        prepared.engine.validate(prepared.result, set(), current)


def test_new_obstacle_during_compute_prevents_follow_path(
    prepared: SimpleNamespace,
) -> None:
    session = TrialSession.__new__(TrialSession)
    session.graph, session.engine = prepared.graph, prepared.engine
    session.live = SimpleNamespace(
        pose=prepared.initial,
        points=np.array([[0.51, 0.805]]),
    )
    drives = []
    session.actions = SimpleNamespace(drive=drives.append)
    session.enabled = True
    session.generation = 4
    session.target = prepared.goal
    session.blocked = set()
    session.replan = False
    session.state = 'planning'
    session.planned(prepared.result, session.generation)
    assert session.blocked.intersection(prepared.route.edge_ids)
    assert session.replan and session.state == 'waiting'
    assert not drives
