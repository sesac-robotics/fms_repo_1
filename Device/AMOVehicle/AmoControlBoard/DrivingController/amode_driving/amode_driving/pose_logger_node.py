"""Log map and odom poses at 20 Hz on the robot, free of Wi-Fi delay."""

import csv
import math
import time
from pathlib import Path

import rclpy
from rclpy.node import Node
from rclpy.time import Time
from tf2_ros import Buffer, TransformListener

HEADER = ['t', 'map_x', 'map_y', 'map_yaw', 'map_age_s', 'odom_x', 'odom_y', 'odom_yaw']


def yaw_deg(q) -> float:
    rad = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
    return math.degrees(rad)


class PoseLogger(Node):
    def __init__(self) -> None:
        super().__init__('pose_logger')
        self.declare_parameter('output_dir', str(Path.home()))
        out_dir = Path(self.get_parameter('output_dir').value).expanduser()
        self.path = out_dir / time.strftime('pose_log_%H%M%S.csv')
        self.file = self.path.open('w', newline='')
        self.writer = csv.writer(self.file)
        self.writer.writerow(HEADER)
        self.rows = 0
        self.tf = Buffer()
        TransformListener(self.tf, self)
        self.create_timer(0.05, self.tick)
        self.get_logger().info(f'Logging to {self.path} (Ctrl+C to stop)')

    def tick(self) -> None:
        now = self.get_clock().now()
        try:
            m = self.tf.lookup_transform('map', 'base_footprint', Time())
            o = self.tf.lookup_transform('odom', 'base_footprint', Time())
        except Exception:  # noqa: BLE001 - skip rows until both frames exist
            return
        age = (now - Time.from_msg(m.header.stamp)).nanoseconds * 1e-9
        mt, ot = m.transform, o.transform
        self.writer.writerow(
            [
                f'{now.nanoseconds * 1e-9:.3f}',
                f'{mt.translation.x:.4f}',
                f'{mt.translation.y:.4f}',
                f'{yaw_deg(mt.rotation):.2f}',
                f'{age:.3f}',
                f'{ot.translation.x:.4f}',
                f'{ot.translation.y:.4f}',
                f'{yaw_deg(ot.rotation):.2f}',
            ]
        )
        self.rows += 1
        if self.rows % 40 == 0:  # flush and report every 2 s
            self.file.flush()
            self.get_logger().info(
                f'map ({mt.translation.x:+.3f}, {mt.translation.y:+.3f}, '
                f'{yaw_deg(mt.rotation):+6.1f} deg) age {age:.3f} s'
            )

    def close(self) -> None:
        self.file.close()
        self.get_logger().info(f'Saved {self.path} ({self.rows} rows)')


def main() -> None:
    rclpy.init()
    node = PoseLogger()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.close()


if __name__ == '__main__':
    main()
