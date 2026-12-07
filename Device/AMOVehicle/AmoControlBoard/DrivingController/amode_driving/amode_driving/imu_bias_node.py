"""ROS 2 node: /imu_raw -> /imu_unbiased (gyro bias removed, about 31 Hz)."""

import math

import rclpy
from nav_msgs.msg import Odometry
from rclpy.node import Node
from sensor_msgs.msg import Imu

from amode_driving.imu_bias import BiasConfig, BiasRemover


class ImuBias(Node):
    def __init__(self) -> None:
        super().__init__('imu_bias')
        cfg = BiasConfig()
        for name, value in vars(cfg).items():
            setattr(cfg, name, self.declare_parameter(name, value).value)
        self.rm = BiasRemover(cfg)
        self.pub = self.create_publisher(Imu, '/imu_unbiased', 10)
        self.create_subscription(Imu, '/imu_raw', self.on_imu, 50)
        self.create_subscription(Odometry, '/wheel/odom', self.on_wheels, 10)
        self.create_timer(10.0, self.report)
        self.get_logger().info('IMU bias removal: /imu_raw -> /imu_unbiased')

    def now(self) -> float:
        return self.get_clock().now().nanoseconds * 1e-9

    def on_wheels(self, msg: Odometry) -> None:
        tw = msg.twist.twist
        self.rm.wheels(self.now(), math.hypot(tw.linear.x, tw.linear.y), tw.angular.z)

    def on_imu(self, msg: Imu) -> None:
        w = msg.angular_velocity
        out = self.rm.gyro(self.now(), (w.x, w.y, w.z))
        if out is None:
            return
        msg.angular_velocity.x, msg.angular_velocity.y, msg.angular_velocity.z = out
        self.pub.publish(msg)

    def report(self) -> None:
        self.get_logger().info(
            f'gyro z bias {math.degrees(self.rm.bias[2]):+.3f} deg/s '
            f'({self.rm.learned} still samples, '
            f'{"still" if self.rm.still(self.now()) else "moving"})'
        )


def main() -> None:
    rclpy.init()
    rclpy.spin(ImuBias())


if __name__ == '__main__':
    main()
