"""RViz input bridge and 20 Hz onboard trial supervision.

Initial poses and goals arrive as finite drawing-frame metres/radians via a
ROS pose-message queue. Sensor and action ownership stay on the robot. Source loss,
stale sensors, cancellation and shutdown close the independent guard heartbeat.
"""

import json
import queue
import signal
import tempfile
import time
from pathlib import Path

import rclpy
from nav_msgs.msg import Path as PathMessage
from rclpy.clock import Clock, ClockType
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from rclpy.signals import SignalHandlerOptions
from std_msgs.msg import Bool, String

from .geometry import RoadMask
from .graph import LaneGraph
from .lifecycle import LifecycleStarter
from .live_pose import LivePose
from .rviz_io import RVizIO
from .session import TrialSession


class TrialManager(Node):
    def __init__(self) -> None:
        super().__init__('amode_manual_trial_manager')
        self.declare_parameter(
            'maps_dir', str(Path.home() / 'amode_maps/amode_20261201')
        )
        self.declare_parameter('motion_enabled', False)
        self.declare_parameter('unrestricted_goals', False)
        self.declare_parameter('direct_trial', False)
        maps = Path(self.get_parameter('maps_dir').value)
        enabled = self.get_parameter('motion_enabled').value
        self.graph = LaneGraph(maps / 'all_lanes_drawing_odom.json')
        self.graph.allow_unrestricted_goals = self.get_parameter(
            'unrestricted_goals'
        ).value
        self.graph.direct_trial = self.get_parameter('direct_trial').value
        self.mask = RoadMask(maps / 'road_mask.png')
        self.live = LivePose(self)
        self.lifecycle = LifecycleStarter(self)
        self.runtime = Path(tempfile.mkdtemp(prefix='amode-manual-trial-'))
        self.session = TrialSession(
            self,
            self.live,
            self.graph,
            self.mask,
            maps,
            self.runtime / 'runtime.geojson',
            enabled,
        )
        self.run_allowed = self.create_publisher(Bool, '/amode/run_allowed', 1)
        self.status_pub = self.create_publisher(String, '/amode/trial_status', 1)
        retained = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.path_pub = self.create_publisher(PathMessage, '/amode/lane_path', retained)
        self.rviz = RVizIO(self, maps, self.submit)
        self.create_subscription(String, '/amode/guard_status', self.on_guard, 1)
        self.guard: dict = {}
        self.commands: queue.SimpleQueue = queue.SimpleQueue()
        self.health = ''
        self.closing = False
        self.last_status = 0.0
        self.steady = Clock(clock_type=ClockType.STEADY_TIME)
        self.create_timer(0.05, self.tick, clock=self.steady)

    def on_guard(self, message: String) -> None:
        try:
            self.guard = json.loads(message.data)
        except (ValueError, TypeError):
            self.guard = {}

    def submit(self, command: dict) -> None:
        self.commands.put(command)

    def tick(self) -> None:
        if self.closing:
            self.run_allowed.publish(Bool(data=False))
            return
        try:
            self.health = self.live.update()
            self.lifecycle.tick(not self.health and self.live.anchor is not None)
            while not self.commands.empty():
                command = self.commands.get_nowait()
                try:
                    self.session.command(command)
                except ValueError as error:
                    self.session.detail = str(error)
            if self.lifecycle.error:
                self.health = self.lifecycle.error
            self.session.tick(self.health, True)
            post_health = self.live.update()
            if post_health and self.session.target is not None:
                self.session.stop(post_health)
                self.session.allowed = False
            self.run_allowed.publish(Bool(data=self.session.allowed))
            if time.monotonic() - self.last_status > 0.2:
                self.last_status = time.monotonic()
                self.update_status()
        except Exception as error:
            self.session.fault('Trial supervisor error: ' + str(error))
            self.run_allowed.publish(Bool(data=False))
            self.update_status()

    def update_status(self) -> None:
        path = self.session.path
        data = {
            'state': self.session.state,
            'detail': self.session.detail,
            'health': self.health,
            'initialized': self.live.anchor is not None,
            'pose': None if self.live.pose is None else self.live.pose.tolist(),
            'path_samples': 0 if path is None else len(path.poses),
            'obstacle_points': len(self.live.points),
            'goal': None
            if self.session.target is None
            else self.session.target.tolist(),
            'motion_enabled': self.session.enabled,
            'direct_trial': getattr(self.graph, 'direct_trial', False),
            'guard': self.guard,
            'width_m': self.mask.width,
            'height_m': self.mask.height,
            'blocked_edges': len(self.session.blocked),
        }
        self.status_pub.publish(String(data=json.dumps(data)))
        if self.session.path is not None:
            self.path_pub.publish(self.session.path)

    def close(self) -> None:
        self.closing = True
        self.session.stop('Trial process closing')
        self.run_allowed.publish(Bool(data=False))
        end = time.monotonic() + 2.0
        while not self.session.actions.idle and time.monotonic() < end:
            rclpy.spin_once(self, timeout_sec=0.02)
            self.session.actions.tick()


def main() -> None:
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    node = TrialManager()

    def interrupted(_signal: int, _frame: object) -> None:
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGTERM, interrupted)
    previous_int = signal.signal(signal.SIGINT, interrupted)
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        executor.shutdown(timeout_sec=2.0)
        executor.remove_node(node)
        node.close()
        node.destroy_node()
        signal.signal(signal.SIGTERM, previous)
        signal.signal(signal.SIGINT, previous_int)
        if rclpy.ok():
            rclpy.shutdown()
