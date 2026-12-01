"""Own motor output only when the manual-trial manager and fresh inputs permit."""

import json
import math
import signal
import time

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.signals import SignalHandlerOptions
from sensor_msgs.msg import LaserScan
from std_msgs.msg import Bool, String

from .safety import GuardCore, supported_velocity


class GuardNode(Node):
    """Publish preview zeros by default; physical output requires explicit arming."""

    def __init__(self) -> None:
        super().__init__('amode_command_guard')
        self.declare_parameter(
            'motion_enabled', False, ParameterDescriptor(read_only=True)
        )
        enabled = self.get_parameter('motion_enabled').value
        if not isinstance(enabled, bool):
            raise ValueError('motion_enabled must be a boolean')
        self.core = GuardCore(motion_enabled=enabled)
        self.output_topic = '/cmd_vel' if enabled else '/amode/cmd_vel_preview'
        self.output = self.create_publisher(Twist, self.output_topic, 1)
        self.status = self.create_publisher(String, '/amode/guard_status', 1)
        self.allowed = self.create_publisher(Bool, '/amode/guard_allowed', 1)
        self.create_subscription(Twist, '/amode/cmd_vel_safe', self.on_command, 1)
        self.create_subscription(Bool, '/amode/run_allowed', self.on_heartbeat, 1)
        self.create_subscription(
            LaserScan, '/scan', self.on_scan, qos_profile_sensor_data
        )
        self.create_subscription(
            Odometry, '/odom', self.on_odom, qos_profile_sensor_data
        )
        self.steady_clock = Clock(clock_type=ClockType.STEADY_TIME)
        self.create_timer(0.1, self.check_publishers, clock=self.steady_clock)
        self.create_timer(0.05, self.tick, clock=self.steady_clock)
        self.output.publish(Twist())

    def stamped_time(
        self, message: LaserScan | Odometry, limit: float
    ) -> tuple[bool, float]:
        stamp = message.header.stamp.sec + message.header.stamp.nanosec * 1e-9
        age = self.get_clock().now().nanoseconds * 1e-9 - stamp
        valid = stamp > 0 and -0.05 <= age <= limit
        return valid, time.monotonic() - max(age, 0.0)

    def on_heartbeat(self, message: Bool) -> None:
        self.core.heartbeat(message.data, time.monotonic())

    def on_command(self, message: Twist) -> None:
        values = (
            message.linear.x,
            message.linear.y,
            message.linear.z,
            message.angular.x,
            message.angular.y,
            message.angular.z,
        )
        self.core.command(supported_velocity(values), time.monotonic())

    def on_scan(self, message: LaserScan) -> None:
        fresh, received = self.stamped_time(message, 0.5)
        metadata = (
            message.range_min,
            message.range_max,
            message.angle_min,
            message.angle_increment,
        )
        valid = (
            fresh
            and all(math.isfinite(v) for v in metadata)
            and 0 <= message.range_min < message.range_max
            and message.angle_increment != 0
            and any(
                r == math.inf
                or (math.isfinite(r) and message.range_min <= r <= message.range_max)
                for r in message.ranges
            )
        )
        self.core.scan(valid, received)

    def on_odom(self, message: Odometry) -> None:
        fresh, received = self.stamped_time(message, 0.3)
        p, q, t = (
            message.pose.pose.position,
            message.pose.pose.orientation,
            message.twist.twist,
        )
        values = (
            p.x,
            p.y,
            p.z,
            q.x,
            q.y,
            q.z,
            q.w,
            t.linear.x,
            t.linear.y,
            t.linear.z,
            t.angular.x,
            t.angular.y,
            t.angular.z,
        )
        valid = (
            fresh
            and all(math.isfinite(v) for v in values)
            and sum(v * v for v in (q.x, q.y, q.z, q.w)) > 1e-12
        )
        self.core.odom(valid, received)

    def check_publishers(self) -> None:
        try:
            endpoints = self.get_publishers_info_by_topic(self.output_topic)
            exclusive = len(endpoints) == 1 and (
                endpoints[0].node_name == self.get_name()
                and endpoints[0].node_namespace == self.get_namespace()
            )
            if not self.core.motion_enabled:
                exclusive &= not self.get_publishers_info_by_topic('/cmd_vel')
        except Exception:
            exclusive = False
        self.core.publishers(exclusive)

    def tick(self) -> None:
        decision = self.core.evaluate(time.monotonic())
        command = Twist()
        command.linear.x = decision.command.linear_x
        command.angular.z = decision.command.angular_z
        self.output.publish(command)
        self.allowed.publish(Bool(data=decision.allowed))
        self.status.publish(
            String(
                data=json.dumps(
                    {
                        'allowed': decision.allowed,
                        'reason': decision.reason,
                        'motion_enabled': self.core.motion_enabled,
                        'output': self.output_topic,
                    }
                )
            )
        )

    def stop(self) -> None:
        self.core.heartbeat(False, time.monotonic())
        for _ in range(3):
            self.output.publish(Twist())
            time.sleep(0.02)


def main() -> None:
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    node = GuardNode()

    def interrupted(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGTERM, interrupted)
    previous_int = signal.signal(signal.SIGINT, interrupted)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            node.stop()
        finally:
            node.destroy_node()
            signal.signal(signal.SIGTERM, previous)
            signal.signal(signal.SIGINT, previous_int)
            if rclpy.ok():
                rclpy.shutdown()
