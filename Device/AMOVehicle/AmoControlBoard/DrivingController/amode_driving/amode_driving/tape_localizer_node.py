"""Correct AMCL with the camera: match seen yellow tape to the tape map.

Works on straight lanes (corrects across the lane) and in corners (corrects
both axes, where LiDAR alone slides along the walls). dry_run only logs.
"""

import csv
import math
import time
from pathlib import Path

import cv2
import numpy as np
import rclpy
import yaml
from geometry_msgs.msg import PoseWithCovarianceStamped
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from rclpy.time import Time
from sensor_msgs.msg import CompressedImage
from tf2_ros import Buffer, TransformListener

from amode_driving.lane_paint import GroundProjector
from amode_driving.tape_match import TapeMatcher


def yaw_of(q) -> float:
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def yellow_mask(bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return (h > 15) & (h < 40) & (s > 70) & (v > 120)


class TapeLocalizer(Node):
    def __init__(self) -> None:
        super().__init__('tape_localizer')
        p = self.declare_parameter
        p('calibration', '')
        p('tape_map', '')
        p('image_topic', '/amo/pinky_de7b/camera/compressed')
        p('base_frame', 'base_footprint')
        p('dry_run', True)
        p('gain', 0.8)
        p('min_period_s', 1.0)
        p('min_shift_m', 0.008)
        p('max_shift_m', 0.09)
        p('agree_m', 0.015)
        p('output_dir', str(Path.home() / 'runs'))
        p('min_points', 40)
        g = lambda name: self.get_parameter(name).value  # noqa: E731
        if not g('calibration') or not g('tape_map'):
            raise SystemExit('Set -p calibration:=... -p tape_map:=...')
        self.proj = GroundProjector(yaml.safe_load(Path(g('calibration')).read_text()))
        self.top_row = self.proj.row_for(0.6)
        self.matcher = TapeMatcher.from_json(g('tape_map'))
        self.base = g('base_frame')
        self.dry_run = g('dry_run')
        self.gain = float(g('gain'))
        self.period = float(g('min_period_s'))
        self.min_shift, self.max_shift = (
            float(g('min_shift_m')),
            float(g('max_shift_m')),
        )
        self.agree = float(g('agree_m'))
        self.recent: list[tuple[float, float, float]] = []
        self.last_fix = 0.0
        self.min_points = int(g('min_points'))
        self.stats = {'frames': 0, 'seen': 0, 'matched': 0, 'corner': 0, 'applied': 0}
        self.points_sum = 0
        self.tf_buffer = Buffer(cache_time=Duration(seconds=10))
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.pub = self.create_publisher(PoseWithCovarianceStamped, '/initialpose', 1)
        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(CompressedImage, g('image_topic'), self.on_image, qos)
        out = Path(g('output_dir'))
        out.mkdir(parents=True, exist_ok=True)
        self.file = (out / time.strftime('tape_fix_%H%M%S.csv')).open('w', newline='')
        self.csv = csv.writer(self.file)
        self.csv.writerow(
            ['t', 'x', 'y', 'yaw', 'dx', 'dy', 'dyaw_deg', 'inliers', 'rmse', 'axes']
        )
        self.create_timer(5.0, self.summary)
        self.get_logger().info(
            f'Tape localizer: {len(self.matcher.points)} tape points, dry_run={self.dry_run}'
        )

    def pose(self, stamp: Time) -> tuple[float, float, float] | None:
        try:
            tf = self.tf_buffer.lookup_transform('map', self.base, stamp)
        except Exception:  # noqa: BLE001 - outside TF cache or no map yet
            return None
        t = tf.transform
        return t.translation.x, t.translation.y, yaw_of(t.rotation)

    def ground_points(self, img: np.ndarray) -> np.ndarray:
        mask = yellow_mask(img[self.top_row :: 2, ::2])
        vs, us = np.nonzero(mask)
        if len(us) < self.min_points:
            return np.empty((0, 2))
        px = np.column_stack((us * 2, vs * 2 + self.top_row)).astype(float)
        g = self.proj.to_ground(px)
        keep = (g[:, 0] > 0.12) & (g[:, 0] < 0.6) & (np.abs(g[:, 1]) < 0.35)
        g = g[keep]
        if len(g) > 800:
            g = g[np.linspace(0, len(g) - 1, 800).astype(int)]
        return g

    def on_image(self, msg: CompressedImage) -> None:
        self.stats['frames'] += 1
        img = cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return
        stamp = Time.from_msg(msg.header.stamp)
        at = self.pose(stamp) or self.pose(Time())
        ground = self.ground_points(img)
        self.points_sum += len(ground)
        self.stats['seen'] += len(ground) >= self.min_points
        if at is None or len(ground) < self.min_points:
            self.recent.clear()
            return
        fix = self.matcher.match(ground, at)
        if (
            fix is None
            or fix.rmse > 0.012
            or fix.axes == 0
            or abs(fix.dyaw) > math.radians(8)
        ):
            self.recent.clear()
            return
        self.stats['matched'] += 1
        self.stats['corner'] += fix.axes == 2
        self.csv.writerow(
            [
                f'{time.time():.2f}',
                *(f'{v:.4f}' for v in at),
                f'{fix.dx:.4f}',
                f'{fix.dy:.4f}',
                f'{math.degrees(fix.dyaw):.2f}',
                fix.inliers,
                f'{fix.rmse:.4f}',
                fix.axes,
            ]
        )
        self.recent = (self.recent + [(fix.dx, fix.dy, fix.dyaw)])[-2:]
        if len(self.recent) < 2:
            return
        r = np.array(self.recent)
        if np.hypot(*(r[:, :2] - r[:, :2].mean(0)).T).max() > self.agree:
            return
        dx, dy, dyaw = r.mean(0)
        shift = math.hypot(dx, dy)
        if not self.min_shift <= shift <= self.max_shift:
            return
        if time.monotonic() - self.last_fix < self.period:
            return
        now = self.pose(Time())
        if now is None:
            return
        self.recent.clear()
        self.last_fix = time.monotonic()
        verb = 'would shift' if self.dry_run else 'shifting'
        self.get_logger().info(
            f'Tape match ({fix.axes} axes, {fix.inliers} pts, rmse {fix.rmse * 100:.1f} cm): '
            f'{verb} AMCL by ({dx * 100:+.1f}, {dy * 100:+.1f}) cm, {math.degrees(dyaw):+.1f} deg'
        )
        if self.dry_run:
            return
        self.stats['applied'] += 1
        yaw = now[2] + self.gain * dyaw
        out = PoseWithCovarianceStamped()
        out.header.frame_id = 'map'
        out.header.stamp = self.get_clock().now().to_msg()
        out.pose.pose.position.x = now[0] + self.gain * dx
        out.pose.pose.position.y = now[1] + self.gain * dy
        out.pose.pose.orientation.z = math.sin(yaw / 2)
        out.pose.pose.orientation.w = math.cos(yaw / 2)
        cov = [0.0] * 36
        cov[0] = cov[7] = 0.0004  # 2 cm.
        cov[35] = 0.0025  # About 3 degrees.
        out.pose.covariance = cov
        self.pub.publish(out)

    def summary(self) -> None:
        s = self.stats
        avg = self.points_sum / max(s['frames'], 1)
        self.get_logger().info(
            f'{s["frames"]} frames, yellow seen in {s["seen"]} (avg {avg:.0f} pts), '
            f'{s["matched"]} matched ({s["corner"]} with curved tape), '
            f'{s["applied"]} corrections applied'
        )
        self.file.flush()


def main() -> None:
    rclpy.init()
    node = TapeLocalizer()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.file.close()


if __name__ == '__main__':
    main()
