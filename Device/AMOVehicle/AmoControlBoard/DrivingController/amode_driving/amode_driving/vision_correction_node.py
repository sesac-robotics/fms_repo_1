"""Feed camera lane offsets back into AMCL as small lateral pose corrections.

On straight lanes, compares where the camera sees the robot inside its lane
with where AMCL places it relative to the lane graph. When several frames agree
on a lateral error, publishes a corrected /initialpose. dry_run only logs.
"""

import json
import math
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import String
from tf2_ros import Buffer, TransformListener

from amode_driving.vision_correction import LateralCorrector, StraightLanes, usable


def yaw_of(q) -> float:
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


class VisionCorrection(Node):
    def __init__(self) -> None:
        super().__init__('vision_correction')
        self.declare_parameter('graph', '')
        self.declare_parameter('base_frame', 'base_footprint')
        self.declare_parameter('dry_run', True)
        self.declare_parameter('samples', 5)
        self.declare_parameter('min_correction_m', 0.01)
        self.declare_parameter('max_correction_m', 0.08)
        self.declare_parameter('min_period_s', 2.0)
        self.declare_parameter('gain', 0.8)
        graph = self.get_parameter('graph').value
        if not graph:
            raise SystemExit('Set -p graph:=/path/to/lane_graph.geojson')
        self.lanes = StraightLanes.from_geojson(graph)
        self.base = self.get_parameter('base_frame').value
        self.dry_run = self.get_parameter('dry_run').value
        self.gain = float(self.get_parameter('gain').value)
        self.period = float(self.get_parameter('min_period_s').value)
        self.corrector = LateralCorrector(
            samples=int(self.get_parameter('samples').value),
            min_correction_m=float(self.get_parameter('min_correction_m').value),
            max_correction_m=float(self.get_parameter('max_correction_m').value),
        )
        self.tf_buffer = Buffer(cache_time=Duration(seconds=10))
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.pub = self.create_publisher(PoseWithCovarianceStamped, '/initialpose', 1)
        self.create_subscription(String, '/lane_paint/estimate', self.on_estimate, 10)
        self.last_fix = 0.0
        self.count = self.used = 0
        self.create_timer(5.0, self.summary)
        self.get_logger().info(
            f'Vision correction on {graph} ({int(self.lanes.straight.sum())} straight '
            f'segments), dry_run={self.dry_run}'
        )

    def pose(self, stamp: Time) -> tuple[float, float, float] | None:
        try:
            tf = self.tf_buffer.lookup_transform('map', self.base, stamp)
        except Exception:  # noqa: BLE001 - outside TF cache or no map yet
            return None
        t = tf.transform
        return t.translation.x, t.translation.y, yaw_of(t.rotation)

    def on_estimate(self, msg: String) -> None:
        self.count += 1
        est = json.loads(msg.data)
        if not usable(est):
            return
        at = self.pose(Time(nanoseconds=int(est['stamp_ns']))) or self.pose(Time())
        if at is None:
            return
        fix = self.lanes.locate(*at)
        if fix is None:
            self.corrector.reset()
            return
        self.used += 1
        error = self.corrector.add(est['offset_m'], fix)
        if error is None or time.monotonic() - self.last_fix < self.period:
            return
        now = self.pose(Time())
        if now is None:
            return
        shift = self.gain * error
        x = now[0] + shift * fix.normal[0]
        y = now[1] + shift * fix.normal[1]
        self.get_logger().info(
            f'Lateral error {error * 100:+.1f} cm (camera vs map), '
            f'{"would shift" if self.dry_run else "shifting"} AMCL by {shift * 100:+.1f} cm'
        )
        self.last_fix = time.monotonic()
        if self.dry_run:
            return
        out = PoseWithCovarianceStamped()
        out.header.frame_id = 'map'
        out.header.stamp = self.get_clock().now().to_msg()
        out.pose.pose.position.x = x
        out.pose.pose.position.y = y
        out.pose.pose.orientation.z = math.sin(now[2] / 2)
        out.pose.pose.orientation.w = math.cos(now[2] / 2)
        cov = [0.0] * 36
        cov[0] = cov[7] = 0.0004  # 2 cm standard deviation.
        cov[35] = 0.0025  # About 3 degrees.
        out.pose.covariance = cov
        self.pub.publish(out)

    def summary(self) -> None:
        self.get_logger().info(
            f'{self.count} detections, {self.used} on straight lanes '
            f'with both lines, {len(self.corrector.errors)} pending'
        )


def main() -> None:
    rclpy.init()
    node = VisionCorrection()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
