"""ROS 2 node publishing BNO055 data on imu_raw with freeze detection."""

import time

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Imu
from smbus2 import SMBus

from amode_driving.bno055_driver import Bno055, FreezeDetector, decode

READ_FAILURE_LIMIT = 20
ORIENTATION_VAR = 0.0025
GYRO_VAR = 0.0004  # about 1.1 deg/s standard deviation
ACCEL_VAR = 0.04


def diagonal(var: float) -> list[float]:
    return [var, 0.0, 0.0, 0.0, var, 0.0, 0.0, 0.0, var]


class Bno055Node(Node):
    """Stop publishing while the chip is frozen so the EKF falls back to wheels."""

    def __init__(self) -> None:
        super().__init__('pinky_imu_bno055')
        self.declare_parameter('bus', 0)
        self.declare_parameter('rate', 100.0)
        self.declare_parameter('frame_id', 'imu_link')
        self.frame = self.get_parameter('frame_id').value
        self.chip = Bno055(SMBus(self.get_parameter('bus').value))
        self.freeze = FreezeDetector()
        self.pub = self.create_publisher(Imu, 'imu_raw', 10)
        self.failures = 0
        self.frozen = False
        self.last_reconfigure = 0.0
        if not self.configure(tries=10):
            raise RuntimeError('BNO055 init failed; power-cycle the robot')
        self.create_timer(1.0 / self.get_parameter('rate').value, self.tick)

    def configure(self, tries: int) -> bool:
        for attempt in range(1, tries + 1):
            try:
                self.chip.configure()
                self.get_logger().info(f'BNO055 ready (attempt {attempt})')
                return True
            except OSError as exc:
                self.get_logger().warn(f'BNO055 init attempt {attempt} failed: {exc}')
                time.sleep(0.2)
        return False

    def tick(self) -> None:
        try:
            raw = self.chip.read_raw()
        except OSError:
            self.failures += 1
            if self.failures >= READ_FAILURE_LIMIT:
                self.get_logger().error('Repeated read failures; reconfiguring')
                self.configure(tries=3)
                self.failures = 0
            return
        self.failures = 0
        if self.freeze.update(raw):
            if not self.frozen:
                self.get_logger().error('IMU frozen; publishing paused')
                self.frozen = True
            now = time.monotonic()
            if now - self.last_reconfigure > 1.0:
                self.last_reconfigure = now
                self.configure(tries=1)
            return
        if self.frozen:
            self.get_logger().info('IMU updating again; publishing resumed')
            self.frozen = False
        self.pub.publish(self.to_msg(raw))

    def to_msg(self, raw: bytes) -> Imu:
        s = decode(raw)
        m = Imu()
        m.header.stamp = self.get_clock().now().to_msg()
        m.header.frame_id = self.frame
        a, g, q = m.linear_acceleration, m.angular_velocity, m.orientation
        a.x, a.y, a.z = s.accel
        g.x, g.y, g.z = s.gyro
        q.w, q.x, q.y, q.z = s.quat_wxyz
        m.orientation_covariance = diagonal(ORIENTATION_VAR)
        m.angular_velocity_covariance = diagonal(GYRO_VAR)
        m.linear_acceleration_covariance = diagonal(ACCEL_VAR)
        return m


def main() -> None:
    rclpy.init()
    rclpy.spin(Bno055Node())


if __name__ == '__main__':
    main()
