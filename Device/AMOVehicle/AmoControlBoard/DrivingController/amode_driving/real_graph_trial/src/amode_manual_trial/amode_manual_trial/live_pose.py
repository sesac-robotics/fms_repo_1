"""Actual scan/odometry input and a manually anchored track_map -> odom TF.

Sensor headers use ROS wall time. Freshness watchdogs also use monotonic receipt
time. This component never publishes a motor command or assumes simulation truth.
"""

import math
import time
from typing import Any

import numpy as np
from geometry_msgs.msg import TransformStamped
from nav_msgs.msg import Odometry
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan
from tf2_ros import (
    Buffer,
    StaticTransformBroadcaster,
    TransformBroadcaster,
    TransformListener,
)

from .geometry import anchor_transform, compose_pose
from .scan_projector import ScanProjector


class LivePose:
    def __init__(self, node: Any) -> None:
        self.node = node
        self.buffer = Buffer()
        self.listener = TransformListener(self.buffer, node)
        self.projector = ScanProjector(node, self.buffer)
        self.broadcaster = TransformBroadcaster(node)
        self.drawing_origin = StaticTransformBroadcaster(node)
        origin = TransformStamped()
        origin.header.stamp = node.get_clock().now().to_msg()
        origin.header.frame_id, origin.child_frame_id = 'drawing_origin', 'track_map'
        origin.transform.rotation.w = 1.0
        self.drawing_origin.sendTransform(origin)
        self.anchor = self.odom = self.scan = self.pose = None
        self.velocity = (0.0, 0.0)
        self.points = np.empty((0, 2))
        self.odom_at = self.scan_at = -math.inf
        self.wheel_at = -math.inf
        self.odom_stamp = self.scan_stamp = 0.0
        self.error = 'Waiting for odometry and scan'
        self.sensor_group = ReentrantCallbackGroup()
        node.create_subscription(
            Odometry,
            '/odom',
            self.on_odom,
            qos_profile_sensor_data,
            callback_group=self.sensor_group,
        )
        node.create_subscription(
            Odometry,
            '/wheel/odom',
            self.on_wheel,
            qos_profile_sensor_data,
            callback_group=self.sensor_group,
        )
        node.create_subscription(
            LaserScan,
            '/scan',
            self.on_scan,
            qos_profile_sensor_data,
            callback_group=self.sensor_group,
        )

    def stamp_age(self, stamp: Any) -> float:
        current = self.node.get_clock().now().nanoseconds / 1e9
        return current - stamp.sec - stamp.nanosec / 1e9

    def on_odom(self, msg: Odometry) -> None:
        p, q, twist = msg.pose.pose.position, msg.pose.pose.orientation, msg.twist.twist
        values = [p.x, p.y, q.x, q.y, q.z, q.w, twist.linear.x, twist.angular.z]
        if (
            not np.isfinite(values).all()
            or msg.header.frame_id != 'odom'
            or msg.child_frame_id != 'base_footprint'
            or not 0.9 <= sum(v * v for v in (q.x, q.y, q.z, q.w)) <= 1.1
            or not -0.1 <= self.stamp_age(msg.header.stamp) <= 0.3
        ):
            self.odom_at = -math.inf
            return
        pose = np.array(
            [
                p.x,
                p.y,
                math.atan2(
                    2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)
                ),
            ]
        )
        if self.anchor is not None and self.odom is not None:
            yaw_delta = math.atan2(
                math.sin(pose[2] - self.odom[2]), math.cos(pose[2] - self.odom[2])
            )
            if np.linalg.norm(pose[:2] - self.odom[:2]) > 0.15 or abs(yaw_delta) > 0.6:
                self.anchor = self.pose = None
                self.error = 'Odometry reset/jump; set initial pose again'
        self.odom = pose
        self.odom_at = time.monotonic() - max(0, self.stamp_age(msg.header.stamp))

    def on_wheel(self, msg: Odometry) -> None:
        velocity = (msg.twist.twist.linear.x, msg.twist.twist.angular.z)
        age = self.stamp_age(msg.header.stamp)
        if (
            not np.isfinite(velocity).all()
            or not -0.1 <= age <= 0.3
            or msg.header.frame_id != 'odom'
            or msg.child_frame_id != 'base_footprint'
        ):
            self.wheel_at = -math.inf
            return
        self.velocity = velocity
        self.wheel_at = time.monotonic() - max(0.0, age)

    def on_scan(self, msg: LaserScan) -> None:
        if (
            not msg.ranges
            or not msg.header.frame_id
            or not -0.1 <= self.stamp_age(msg.header.stamp) <= 0.5
            or not math.isfinite(msg.angle_increment)
            or msg.angle_increment <= 0
        ):
            self.scan_at = -math.inf
            return
        self.scan = msg
        self.projector.push(msg)
        self.scan_at = time.monotonic() - max(0, self.stamp_age(msg.header.stamp))

    def initialize(self, pose: list[float]) -> None:
        if self.odom is None or time.monotonic() - self.odom_at > 0.3:
            raise ValueError('Fresh actual odometry is required')
        if time.monotonic() - self.wheel_at > 0.3:
            raise ValueError('Wheel feedback is stale; check the base watchdog')
        if abs(self.velocity[0]) > 0.003 or abs(self.velocity[1]) > 0.015:
            raise ValueError('Stop the robot before setting its initial pose')
        self.anchor = anchor_transform(pose, self.odom)
        self.projector.reset()
        self.pose = np.asarray(pose, dtype=float)

    def update(self) -> str:
        now = time.monotonic()
        if now - self.wheel_at > 0.3:
            return 'Wheel feedback is stale; check the base watchdog'
        if now - self.odom_at > 0.3 or now - self.scan_at > 0.5:
            return 'Odometry or LiDAR is stale'
        if self.anchor is None:
            return 'Set initial position and heading on the map'
        self.pose = compose_pose(self.anchor, self.odom)
        t = TransformStamped()
        t.header.stamp = self.node.get_clock().now().to_msg()
        t.header.frame_id, t.child_frame_id = 'track_map', 'odom'
        t.transform.translation.x, t.transform.translation.y = map(
            float, self.anchor[:2]
        )
        t.transform.rotation.z = math.sin(self.anchor[2] / 2)
        t.transform.rotation.w = math.cos(self.anchor[2] / 2)
        self.broadcaster.sendTransform(t)
        self.points, self.error = self.projector.update(self.anchor)
        return self.error
