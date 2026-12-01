#!/usr/bin/env python3
# Print raw wheel odometry (/wheel/odom) and EKF output (/odom) side by side.
import math

import rclpy
from nav_msgs.msg import Odometry
from rclpy.node import Node


def yaw(q):
    return math.degrees(
        math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
    )


class Cmp(Node):
    def __init__(self):
        super().__init__('odom_compare')
        self.w = self.e = None
        self.create_subscription(
            Odometry, '/wheel/odom', lambda m: setattr(self, 'w', m), 10
        )
        self.create_subscription(Odometry, '/odom', lambda m: setattr(self, 'e', m), 10)
        self.create_timer(0.5, self.show)

    def show(self):
        if not (self.w and self.e):
            print(
                '… waiting (wheel:',
                self.w is not None,
                ' ekf:',
                self.e is not None,
                ')',
            )
            return
        pw, pe = self.w.pose.pose, self.e.pose.pose
        print(
            f'wheel x {pw.position.x:+.3f} y {pw.position.y:+.3f} yaw {yaw(pw.orientation):+7.1f}° | '
            f'EKF x {pe.position.x:+.3f} y {pe.position.y:+.3f} yaw {yaw(pe.orientation):+7.1f}° | '
            f'EKF yaw rate {math.degrees(self.e.twist.twist.angular.z):+6.1f}°/s'
        )


rclpy.init()
rclpy.spin(Cmp())
