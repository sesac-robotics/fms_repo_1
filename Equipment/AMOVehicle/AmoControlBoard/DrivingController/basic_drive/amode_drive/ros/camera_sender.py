"""Pinky side: send camera JPEGs to the laptop over UDP (no retransmission).

Reads the JPEG the Pinky camera node already publishes on
/camera/image_raw/compressed (no second camera open, no re-encode) and sends it
with its capture time. Standard messages only.

    python3 -m amode_drive.ros.camera_sender --ros-args -p host:=192.168.0.10
"""

from __future__ import annotations

import socket
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage

from amode_drive.frames import Frame, split

PARAMS = {
    'host': '',  # Laptop address; required.
    'port': 47000,
    'vehicle': 1,
    'topic': '/camera/image_raw/compressed',
    'max_hz': 15.0,
}


class CameraSender(Node):
    def __init__(self) -> None:
        super().__init__('amode_camera_sender')
        self.p = {k: self.declare_parameter(k, v).value for k, v in PARAMS.items()}
        if not self.p['host']:
            raise SystemExit('set the laptop address: -p host:=<ip>')
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 20)
        self.addr = (self.p['host'], int(self.p['port']))
        self.seq, self.sent, self.last = 0, 0, 0.0
        self.create_subscription(
            CompressedImage, self.p['topic'], self.on_image, qos_profile_sensor_data
        )
        self.create_timer(5.0, self.report)

    def on_image(self, msg: CompressedImage) -> None:
        now = time.monotonic()
        if now - self.last < 1.0 / self.p['max_hz']:
            return
        if 'jpeg' not in msg.format.lower() and 'jpg' not in msg.format.lower():
            self.get_logger().error(f'not JPEG: {msg.format}', once=True)
            return
        self.last = now
        cap = msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec
        frame = Frame(int(self.p['vehicle']), self.seq, cap, time.time_ns(),
                      bytes(msg.data))  # fmt: skip
        self.seq = (self.seq + 1) % (1 << 32)
        try:
            for datagram in split(frame):
                self.sock.sendto(datagram, self.addr)
            self.sent += 1
        except (OSError, ValueError) as e:
            self.get_logger().warn(f'send failed: {e}', throttle_duration_sec=2.0)

    def report(self) -> None:
        self.get_logger().info(f'{self.sent} frames sent to {self.addr}')


def main() -> None:
    rclpy.init()
    node = CameraSender()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
