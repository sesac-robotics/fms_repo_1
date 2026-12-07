"""Camera help on corner exits, between Nav2 and the base driver.

Subscribes to the normal /cmd_vel (Nav2 or teleop) and the camera lane
estimate, and publishes the driver command on /cmd_vel_lk. The command passes
through unchanged except on the straight right after a corner, where the
camera lane centre is blended in for a few seconds. Also stops the robot when
/cmd_vel goes quiet, because the base keeps the last command forever.
"""

import json
import time

import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node
from std_msgs.msg import String

from amode_driving.lane_keep import ExitKeeper, KeepConfig


class LaneKeeper(Node):
    def __init__(self) -> None:
        super().__init__('lane_keeper')
        self.cfg = KeepConfig()
        for name, value in vars(self.cfg).items():
            setattr(self.cfg, name, self.declare_parameter(name, value).value)
        self.add_on_set_parameters_callback(self.on_params)
        self.keeper = ExitKeeper(self.cfg)
        self.enabled = self.declare_parameter('enabled', True).value
        self.vision_timeout = self.declare_parameter('vision_timeout_s', 0.5).value
        self.cmd_timeout = self.declare_parameter('cmd_timeout_s', 0.5).value
        self.pub = self.create_publisher(Twist, '/cmd_vel_lk', 10)
        self.create_subscription(Twist, '/cmd_vel', self.on_cmd, 10)
        self.create_subscription(String, '/lane_paint/estimate', self.on_est, 10)
        self.est: dict | None = None
        self.est_time = 0.0
        self.last_cmd = 0.0
        self.stopped = True
        self.window: list[tuple[float, float]] = []  # (share, offset) per exit.
        self.create_timer(0.1, self.watchdog)
        self.get_logger().info(
            f'Lane keeper (corner exits): /cmd_vel -> /cmd_vel_lk, '
            f'enabled={self.enabled}'
        )

    def on_params(self, params):
        from rcl_interfaces.msg import SetParametersResult

        for p in params:
            if p.name == 'enabled':
                self.enabled = p.value
            elif hasattr(self.cfg, p.name):
                setattr(self.cfg, p.name, p.value)
        return SetParametersResult(successful=True)

    def on_est(self, msg: String) -> None:
        self.est = json.loads(msg.data)
        self.est_time = time.monotonic()

    def on_cmd(self, msg: Twist) -> None:
        now = time.monotonic()
        self.last_cmd = now
        self.stopped = False
        out = Twist()
        out.linear.x = msg.linear.x
        out.angular.z = msg.angular.z
        if self.enabled:
            fresh = now - self.est_time < self.vision_timeout
            est = self.est if fresh else None
            out.angular.z, share = self.keeper.update(
                now, msg.linear.x, msg.angular.z, est
            )
            in_window = self.keeper.exit_time is not None
            if in_window:
                offset = est['offset_m'] if share and est else float('nan')
                self.window.append((share, offset))
            elif self.window:
                self.report()
        self.pub.publish(out)

    def report(self) -> None:
        used = [o for s, o in self.window if s > 0]
        pct = 100 * len(used) / len(self.window)
        if used:
            first, last = used[0] * 100, used[-1] * 100
            text = f'offset {first:+.1f} -> {last:+.1f} cm'
        else:
            text = 'no trusted lane seen'
        self.get_logger().info(f'Corner exit: camera on {pct:.0f}%, {text}')
        self.window.clear()

    def watchdog(self) -> None:
        if not self.stopped and time.monotonic() - self.last_cmd > self.cmd_timeout:
            self.pub.publish(Twist())
            self.stopped = True


def main() -> None:
    rclpy.init()
    node = LaneKeeper()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        node.pub.publish(Twist())


if __name__ == '__main__':
    main()
