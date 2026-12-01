"""One trial goal owner: initialize, plan, follow, stop, reroute and wait."""

import time
from pathlib import Path
from typing import Any

import numpy as np

from .geometry import blocked_edges
from .operator_inputs import destination, initial_pose
from .planning import PlanEngine
from .progress import RouteProgress
from .route_actions import RouteActions, controller_outcome


class TrialSession:
    def __init__(
        self,
        node: Any,
        live: Any,
        graph: Any,
        mask: Any,
        maps: Path,
        runtime: Path,
        enabled: bool,
    ):
        self.live, self.graph, self.mask, self.enabled = live, graph, mask, enabled
        self.engine = PlanEngine(graph, mask, maps, runtime)
        self.actions = RouteActions(node, self.planned, self.finished, self.fault)
        self.state, self.detail = (
            'uninitialized',
            'Set actual initial position and heading',
        )
        self.target = self.route = self.path = None
        self.blocked: set[int] = set()
        self.generation = 0
        self.progress = RouteProgress(graph)
        self.replan = self.allowed = False
        self.last_geometry = self.retry_at = 0.0

    def stop(self, reason: str) -> None:
        self.allowed = self.replan = False
        self.target = None
        self.generation += 1
        self.actions.cancel()
        self.state, self.detail = 'stopped', reason

    def fault(self, reason: str) -> None:
        self.stop(reason)
        self.state = 'fault'

    def command(self, command: dict) -> None:
        op = command['op']
        if op == 'stop':
            self.stop('Operator stop; no command will be replayed')
        elif op == 'initial':
            if not self.actions.idle:
                raise ValueError('Stop and wait before changing the initial pose')
            pose = initial_pose(command, self.graph, self.mask)
            self.stop('Initial pose updated')
            self.live.initialize(pose)
            self.route = self.path = None
            self.state, self.detail = 'ready', 'Initial pose set; click a destination'
        elif op == 'goal':
            if self.live.anchor is None:
                raise ValueError('Set the actual initial position and heading first')
            goal, arrived = destination(command, self.graph, self.mask, self.live.pose)
            if arrived:
                self.stop('Already at the selected stopping position')
                self.state = 'arrived_estimated'
                return
            self.allowed = False
            self.actions.cancel()
            self.generation += 1
            self.route = self.path = None
            self.target, self.replan = goal, True
            self.state, self.detail = (
                'planning',
                'Goal accepted; checking a directed route',
            )

    def planned(self, result: Any, generation: int) -> None:
        if generation != self.generation or self.target is None:
            return
        try:
            if not getattr(self.graph, 'direct_trial', False):
                self.blocked = blocked_edges(
                    self.graph.nodes, self.graph.edges, self.live.points
                )
            route = self.engine.validate(result, self.blocked, self.live.pose)
            self.route, self.path = route, result.path
            self.progress.reset(route)
            if not self.enabled:
                self.state, self.detail = (
                    'preview',
                    'Path preview only; motors disconnected',
                )
            else:
                self.actions.drive(self.path)
                self.state, self.detail = (
                    'following',
                    'Following the approved lane route',
                )
        except (ValueError, KeyError) as error:
            self.replan = True
            self.retry_at = time.monotonic() + 1.0
            self.state, self.detail = 'waiting', str(error)

    def finished(self, result: Any) -> None:
        self.allowed = False
        self.target = None
        self.state, self.detail = controller_outcome(result)

    def geometry(self) -> None:
        if getattr(self.graph, 'direct_trial', False):
            self.blocked = set()
            return
        self.blocked = blocked_edges(
            self.graph.nodes, self.graph.edges, self.live.points
        )
        if (
            self.route is None
            or self.target is None
            or self.state not in ('following', 'preview')
        ):
            return
        if self.progress.obstructed(self.live.pose, self.blocked):
            self.allowed = False
            self.actions.cancel()
            self.replan = True
            self.state, self.detail = (
                'rerouting',
                'Obstacle: stopped; searching permitted alternatives',
            )

    def tick(self, health: str, client_fresh: bool) -> None:
        self.allowed = False
        self.actions.tick()
        if self.target is not None and (health or not client_fresh):
            self.stop(
                health or 'Map console disconnected; select a new goal after reconnect'
            )
        if self.live.anchor is None:
            if self.target is not None:
                self.stop('Initial reference lost; initialize again')
            return
        if health:
            return
        if not getattr(
            self.graph, 'direct_trial', False
        ) and not self.mask.footprint_clear(self.live.pose[None, :]):
            self.stop('Estimated robot footprint left the drawing road')
            return
        now = time.monotonic()
        if now - self.last_geometry >= 0.5:
            self.last_geometry = now
            self.geometry()
        if self.replan and self.actions.idle and now >= self.retry_at:
            self.replan = False
            try:
                if not self.actions.ready():
                    raise ValueError('Waiting for Nav2 lifecycle activation')
                if (
                    abs(self.live.velocity[0]) > 0.003
                    or abs(self.live.velocity[1]) > 0.015
                ):
                    raise ValueError(
                        'Waiting for measured standstill before replanning'
                    )
                start = self.engine.prepare(self.live.pose, self.target, self.blocked)
                self.actions.plan(
                    str(self.engine.runtime),
                    start,
                    self.engine.goal_id,
                    self.generation,
                )
                self.state, self.detail = (
                    'planning',
                    'Computing a route around live obstacles',
                )
            except ValueError as error:
                self.replan, self.retry_at = True, now + 1.0
                self.state, self.detail = 'waiting', str(error)
        if (
            self.actions.following
            and self.path is not None
            and not getattr(self.graph, 'direct_trial', False)
        ):
            points = np.array(
                [[p.pose.position.x, p.pose.position.y] for p in self.path.poses]
            )
            if self.progress.departed(self.live.pose, points, now):
                self.stop('More than 5 cm from the approved path for 0.5 seconds')
            else:
                self.allowed = (
                    self.enabled and not self.replan and self.state == 'following'
                )
        elif self.actions.following:
            self.allowed = self.enabled and self.state == 'following'
