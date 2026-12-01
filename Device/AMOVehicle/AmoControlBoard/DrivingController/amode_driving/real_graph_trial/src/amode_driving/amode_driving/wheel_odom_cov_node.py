"""Republish wheel odometry with twist covariance; the vendor driver sends zeros."""

import rclpy
from nav_msgs.msg import Odometry
from rclpy.node import Node

UNUSED_VAR = 1e6


def twist_covariance(vx_var: float, vy_var: float, wz_var: float) -> list[float]:
    """Return a 6x6 row-major covariance for (vx, vy, vz, wx, wy, wz)."""
    c = [0.0] * 36
    c[0], c[7], c[35] = vx_var, vy_var, wz_var
    c[14] = c[21] = c[28] = UNUSED_VAR
    return c


class WheelOdomCov(Node):
    """Trust wheel speed; trust wheel yaw rate less than the IMU gyro."""

    def __init__(self) -> None:
        super().__init__('wheel_odom_cov')
        self.declare_parameter('vx_var', 1e-4)  # about 1 cm/s
        self.declare_parameter('vy_var', 1e-4)  # differential drive: no side slip
        self.declare_parameter('wz_var', 0.01)  # about 5.7 deg/s; 25x the gyro var
        self.cov = twist_covariance(
            self.get_parameter('vx_var').value,
            self.get_parameter('vy_var').value,
            self.get_parameter('wz_var').value,
        )
        self.pub = self.create_publisher(Odometry, '/wheel/odom_cov', 10)
        self.create_subscription(Odometry, '/wheel/odom', self.on_odom, 10)

    def on_odom(self, msg: Odometry) -> None:
        msg.twist.covariance = self.cov
        self.pub.publish(msg)


def main() -> None:
    rclpy.init()
    rclpy.spin(WheelOdomCov())


if __name__ == '__main__':
    main()
