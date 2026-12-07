"""ROS 2 node: our own Pinky camera stream for lane finding, at a chosen rate.

Same camera command and image geometry as the AI-interface sender (rpicam-vid,
640 x 480, rotation 180, MJPEG), so the lane camera calibration stays valid,
but with a configurable frame rate (default 10 fps instead of 5). Only one
program can open the camera, so stop the AI-interface sender first.
"""

import subprocess

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import CompressedImage

from amode_driving.jpeg_stream import split_jpegs


class LaneCamera(Node):
    def __init__(self) -> None:
        super().__init__('lane_camera')
        fps = self.declare_parameter('fps', 10).value
        topic = self.declare_parameter('topic', '/lane_camera/compressed').value
        self.frame_id = self.declare_parameter('frame_id', 'camera').value
        self.pub = self.create_publisher(CompressedImage, topic, 2)
        cmd = [
            'rpicam-vid', '--nopreview', '--timeout', '0',
            '--width', '640', '--height', '480', '--rotation', '180',
            '--framerate', str(fps), '--codec', 'mjpeg', '--flush', '--output', '-',
        ]  # fmt: skip
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=0)
        self.get_logger().info(f'Lane camera {fps} fps -> {topic}')

    def run(self) -> None:
        buffer = bytearray()
        while rclpy.ok():
            chunk = self.proc.stdout.read(65536)
            if not chunk:
                self.get_logger().error('rpicam-vid stopped (camera busy?)')
                return
            buffer += chunk
            for jpeg in split_jpegs(buffer):
                msg = CompressedImage()
                msg.header.stamp = self.get_clock().now().to_msg()
                msg.header.frame_id = self.frame_id
                msg.format = 'jpeg'
                msg.data = jpeg
                self.pub.publish(msg)

    def close(self) -> None:
        self.proc.terminate()


def main() -> None:
    rclpy.init()
    node = LaneCamera()
    try:
        node.run()
    except KeyboardInterrupt:
        pass
    finally:
        node.close()


if __name__ == '__main__':
    main()
