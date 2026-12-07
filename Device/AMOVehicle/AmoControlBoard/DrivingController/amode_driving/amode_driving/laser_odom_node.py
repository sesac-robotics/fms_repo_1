"""Laser odometry: scan-to-keyframe matching, published as twist for the EKF.

Wheels cannot see side slip on a tilted floor and the EKF assumes vy = 0.
This node measures vx, vy and yaw rate from the LiDAR so the EKF can.
"""

import math

import numpy as np
import rclpy
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import LaserScan
from tf2_ros import Buffer, TransformListener

from amode_driving import scan_matcher as sm

UNUSED_VAR = 1e6


def yaw_of(q) -> float:
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


class LaserOdom(Node):
    def __init__(self) -> None:
        super().__init__('laser_odom')
        defaults = {
            'base_frame': 'base_footprint',
            'odom_frame': 'odom',
            'range_min': 0.08,
            'range_max': 3.0,
            'step': 1,  # Keep every n-th beam; the KD-tree makes all beams cheap.
            'max_rmse': 0.02,
            'keyframe_dist': 0.05,
            'keyframe_yaw': 0.10,
            'var_floor': 1e-5,  # (m/s)^2; about 3 mm/s.
        }
        for name, value in defaults.items():
            self.declare_parameter(name, value)
        self.p = {k: self.get_parameter(k).value for k in defaults}
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.base_laser: sm.Pose | None = None
        self.kf: sm.Reference | None = None
        self.pose_in_kf: sm.Pose = (0.0, 0.0, 0.0)
        self.last_delta: sm.Pose = (0.0, 0.0, 0.0)
        self.last_stamp: float | None = None
        self.lost = 0
        self.pub = self.create_publisher(Odometry, '/laser/odom', 10)
        self.create_subscription(
            LaserScan, '/scan', self.on_scan, qos_profile_sensor_data
        )
        self.get_logger().info('Laser odometry publishing /laser/odom')

    def laser_pose(self, frame: str) -> sm.Pose | None:
        """Static pose of the laser in the base frame, looked up once."""
        if self.base_laser is None:
            try:
                tf = self.tf_buffer.lookup_transform(
                    self.p['base_frame'], frame, Time()
                )
            except Exception:  # noqa: BLE001 - TF not ready yet
                return None
            t = tf.transform
            self.base_laser = (t.translation.x, t.translation.y, yaw_of(t.rotation))
        return self.base_laser

    def set_keyframe(self, points: np.ndarray) -> None:
        self.kf = sm.Reference(points)
        self.pose_in_kf = (0.0, 0.0, 0.0)

    def on_scan(self, msg: LaserScan) -> None:
        mount = self.laser_pose(msg.header.frame_id)
        if mount is None:
            return
        pts = sm.scan_points(
            np.asarray(msg.ranges),
            msg.angle_min,
            msg.angle_increment,
            self.p['range_min'],
            self.p['range_max'],
            self.p['step'],
        )
        pts = sm.transform(pts, mount)
        stamp = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
        if self.kf is None or self.last_stamp is None:
            self.set_keyframe(pts)
            self.last_stamp = stamp
            return
        dt = stamp - self.last_stamp
        if dt <= 0.0:
            return
        guess = sm.compose(self.pose_in_kf, self.last_delta)
        m = sm.match(pts, self.kf, guess=guess)
        if m is None or m.rmse_m > self.p['max_rmse']:
            self.lost += 1
            if self.lost % 10 == 1:
                self.get_logger().warn(f'Scan match rejected ({self.lost} so far)')
            self.set_keyframe(pts)
            self.last_delta, self.last_stamp = (0.0, 0.0, 0.0), stamp
            return
        delta = sm.compose(sm.inverse(self.pose_in_kf), m.pose)
        self.publish(msg, delta, m.cov, dt)
        self.pose_in_kf, self.last_delta, self.last_stamp = m.pose, delta, stamp
        moved = math.hypot(m.pose[0], m.pose[1])
        if moved > self.p['keyframe_dist'] or abs(m.pose[2]) > self.p['keyframe_yaw']:
            self.set_keyframe(pts)

    def publish(
        self, scan: LaserScan, delta: sm.Pose, cov: np.ndarray, dt: float
    ) -> None:
        out = Odometry()
        out.header.stamp = scan.header.stamp
        out.header.frame_id = self.p['odom_frame']
        out.child_frame_id = self.p['base_frame']
        out.twist.twist.linear.x = delta[0] / dt
        out.twist.twist.linear.y = delta[1] / dt
        out.twist.twist.angular.z = delta[2] / dt
        floor = self.p['var_floor']
        c = [0.0] * 36
        # Two scans share the keyframe error, so scale its variance by 2.
        c[0] = max(2 * cov[0, 0] / dt**2, floor)
        c[1] = c[6] = 2 * cov[0, 1] / dt**2
        c[7] = max(2 * cov[1, 1] / dt**2, floor)
        c[35] = max(2 * cov[2, 2] / dt**2, floor)
        c[14] = c[21] = c[28] = UNUSED_VAR
        out.twist.covariance = c
        out.pose.covariance = [UNUSED_VAR if i % 7 == 0 else 0.0 for i in range(36)]
        self.pub.publish(out)


def main() -> None:
    rclpy.init()
    rclpy.spin(LaserOdom())


if __name__ == '__main__':
    main()
