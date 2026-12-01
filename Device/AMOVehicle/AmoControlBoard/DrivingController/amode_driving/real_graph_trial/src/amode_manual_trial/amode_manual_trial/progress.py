"""Track one route occurrence and sustained approved-path departure."""

from typing import Any

import numpy as np


class RouteProgress:
    def __init__(self, graph: Any) -> None:
        self.graph, self.route = graph, None
        self.cursor = 0
        self.xte_since = None

    def reset(self, route: Any) -> None:
        self.route, self.cursor, self.xte_since = route, 0, None

    def obstructed(self, pose: np.ndarray, blocked: set[int]) -> bool:
        nodes = [self.graph.nodes[i] for i in self.route.node_ids]
        points = np.array([[n['x'], n['y']] for n in nodes])
        begin = max(0, self.cursor - 2)
        end = min(len(points), self.cursor + 50)
        distance = np.linalg.norm(points[begin:end] - pose[:2], axis=1)
        self.cursor = max(self.cursor, begin + int(np.argmin(distance)))
        return bool(
            blocked.intersection(self.route.edge_ids[max(0, self.cursor - 1) :])
        )

    def departed(self, pose: np.ndarray, points: np.ndarray, now: float) -> bool:
        xte = float(np.linalg.norm(points - pose[:2], axis=1).min())
        self.xte_since = (self.xte_since or now) if xte > 0.05 else None
        return self.xte_since is not None and now - self.xte_since > 0.5
