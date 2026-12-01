"""Serialized SetRouteGraph, ComputeRoute and FollowPath ownership.

All futures are advanced by tick(); ROS callbacks never wait synchronously.
Graph replacement is allowed only after previous actions reached a terminal state.
"""

import time
from typing import Any

from nav2_msgs.action import ComputeRoute, FollowPath
from nav2_msgs.srv import SetRouteGraph
from rclpy.action import ActionClient


def controller_outcome(result: Any) -> tuple[str, str]:
    """Translate a terminal controller response without claiming physical truth."""
    if result.status == 4 and result.result.error_code == 0:
        return 'arrived_estimated', 'Controller reports arrival; odometry estimate'
    return 'stopped', 'Controller stopped or failed; choose a goal again'


class RouteActions:
    def __init__(self, node: Any, planned: Any, finished: Any, fault: Any) -> None:
        self.route = ActionClient(node, ComputeRoute, '/amode_trial/compute_route')
        self.follow = ActionClient(node, FollowPath, '/amode_trial/follow_path')
        self.graph = node.create_client(
            SetRouteGraph, '/amode_trial/route_server/set_route_graph'
        )
        self.planned, self.finished, self.fault = planned, finished, fault
        self.phase = 'idle'
        self.future = self.handle = self.result = None
        self.aborting = self.cancel_sent = False
        self.deadline = 0.0
        self.token = 0
        self.failed = False
        self.request = None

    @property
    def idle(self) -> bool:
        return self.phase == 'idle' and not self.failed

    @property
    def following(self) -> bool:
        return self.phase == 'follow_result' and not self.aborting

    def ready(self) -> bool:
        return (
            self.graph.service_is_ready()
            and self.route.server_is_ready()
            and self.follow.server_is_ready()
        )

    def _wait(self, phase: str, future: Any) -> None:
        self.phase, self.future = phase, future
        self.deadline = time.monotonic() + 10.0

    def plan(self, graph_file: str, start: int, goal: int, token: int) -> None:
        if not self.idle:
            raise RuntimeError('Previous navigation action has not terminated')
        self.aborting = self.cancel_sent = False
        self.token = token
        self.request = ComputeRoute.Goal(
            start_id=start, goal_id=goal, use_start=True, use_poses=False
        )
        self._wait(
            'graph',
            self.graph.call_async(SetRouteGraph.Request(graph_filepath=graph_file)),
        )

    def drive(self, path: Any) -> None:
        if not self.idle:
            raise RuntimeError('Another navigation action is active')
        self.aborting = self.cancel_sent = False
        self._wait(
            'follow_send',
            self.follow.send_goal_async(
                FollowPath.Goal(
                    path=path,
                    controller_id='FollowPath',
                    goal_checker_id='goal_checker',
                )
            ),
        )

    def cancel(self) -> None:
        self.aborting = True
        if self.handle is not None and not self.cancel_sent:
            self.handle.cancel_goal_async()
            self.cancel_sent = True
            self.deadline = time.monotonic() + 10.0

    def _idle(self) -> None:
        self.phase = 'idle'
        self.future = self.handle = self.result = None

    def tick(self) -> None:
        if self.phase == 'idle':
            return
        if not self.future.done():
            if self.aborting and self.handle is not None:
                self.cancel()
            if self.phase != 'follow_result' or self.aborting:
                if time.monotonic() > self.deadline:
                    if not self.failed:
                        self.failed = True
                        self.fault(
                            'Navigation cancellation/service timed out; restart trial'
                        )
                    self.cancel()
            return
        try:
            value = self.future.result()
            phase = self.phase
            if phase.endswith('_send'):
                if not value.accepted:
                    self._idle()
                    if not self.aborting:
                        self.fault('Navigation action rejected')
                    return
                self.handle = value
                self._wait(phase.replace('_send', '_result'), value.get_result_async())
                if self.aborting:
                    self.cancel()
                return
            if self.aborting:
                self._idle()
                return
            if phase == 'graph':
                if not value.success:
                    raise RuntimeError('Route graph replacement failed')
                self._wait('route_send', self.route.send_goal_async(self.request))
            elif phase == 'route_result':
                token = self.token
                self._idle()
                if value.status != 4 or value.result.error_code != 0:
                    raise RuntimeError('Route Server could not produce a route')
                self.planned(value.result, token)
            elif phase == 'follow_result':
                self._idle()
                self.finished(value)
        except Exception as error:
            self.cancel()
            self.failed = True
            self._idle()
            self.fault(str(error))
