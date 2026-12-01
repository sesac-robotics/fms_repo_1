"""Pure node-selection contract; no simulator, ROS node or generated join path."""

import json
import math

from amode_manual_trial.direct_plan import select_route
from amode_manual_trial.graph import LaneGraph


def test_manual_clicks_use_only_existing_directed_nodes(tmp_path):
    coordinates = [
        (0, 0, 0, 0),
        (1, 0.2, 0, 0),
        (2, 0, 0, math.pi / 2),
        (3, 0, 0.2, math.pi / 2),
        (5, 0.2, 0.2, 0),
        (4, 0.2, 0.2, 0),
    ]
    nodes = [
        {'id': i, 'x': x, 'y': y, 'yaw': yaw, 'goal_allowed': False}
        for i, x, y, yaw in coordinates
    ]
    edges = [
        {'id': i, 'start': a, 'end': b, 'cost': cost}
        for i, a, b, cost in [
            (10, 0, 1, 1),
            (11, 2, 3, 2),
            (12, 3, 4, 3),
            (13, 1, 4, 4),
        ]
    ]
    path = tmp_path / 'graph.json'
    path.write_text(json.dumps({'frame': 'odom', 'nodes': nodes, 'edges': edges}))
    graph = LaneGraph(path)
    north = select_route(graph, [-0.2, -0.4, math.pi / 2], [0.2, 0.2])
    east = select_route(graph, [0, 0, 0], [0.2, 0.2])
    assert north.node_ids == (2, 3, 4) and north.edge_ids == (11, 12)
    assert east.node_ids == (0, 1, 4) and east.edge_ids == (10, 13)
    assert north.cost == east.cost == 5
    assert len(graph.nodes) == 6 and len(graph.edges) == 4
