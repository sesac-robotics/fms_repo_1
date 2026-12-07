"""Lane offset from the camera, computed on the Pinky with our own detector.

Subscribes to the JPEG stream, publishes the lane centre offset and heading
relative to the robot, and logs them with our map pose at the capture time.
Measurement only: this node never commands the robot.
"""

import csv
import json
import math
import time
from pathlib import Path

import cv2
import numpy as np
import rclpy
import yaml
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from rclpy.time import Time
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import String
from tf2_ros import Buffer, TransformListener

from amode_driving.lane_paint import GroundProjector, LaneFinder, paint_mask, white_lines, yellow_lines

FIELDS = [
    'capture_s',
    'latency_ms',
    'valid',
    'reason',
    'sides',
    'offset_m',
    'heading_deg',
    'width_m',
    'map_x',
    'map_y',
    'map_yaw',
]


def yaw_of(q) -> float:
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


class LanePaintNode(Node):
    def __init__(self) -> None:
        super().__init__('lane_paint')
        self.declare_parameter('calibration', '')
        self.declare_parameter('image_topic', '/amo/pinky_de7b/camera/compressed')
        self.declare_parameter('base_frame', 'base_footprint')
        self.declare_parameter('output_dir', str(Path.home()))
        calib = self.get_parameter('calibration').value
        if not calib:
            raise SystemExit('Set -p calibration:=/path/to/pinky_xxx.yaml')
        config = yaml.safe_load(Path(calib).read_text())
        width = float(config.get('lane_width_m', 0.19))
        self.finder = LaneFinder(GroundProjector(config), lane_width_m=width)
        self.base = self.get_parameter('base_frame').value
        out = Path(self.get_parameter('output_dir').value)
        out.mkdir(parents=True, exist_ok=True)
        self.path = out / time.strftime('lane_paint_%H%M%S.csv')
        self.file = self.path.open('w', newline='')
        self.writer = csv.writer(self.file)
        self.writer.writerow(FIELDS)
        self.tf_buffer = Buffer(cache_time=Duration(seconds=10))
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.pub = self.create_publisher(String, '/lane_paint/estimate', 10)
        self.declare_parameter('debug_image', True)
        self.debug = self.get_parameter('debug_image').value
        self.debug_pub = self.create_publisher(
            CompressedImage, '/lane_paint/debug/compressed', 1
        )
        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        topic = self.get_parameter('image_topic').value
        self.create_subscription(CompressedImage, topic, self.on_image, qos)
        self.count = self.valid = 0
        self.ms_sum = 0.0
        self.create_timer(5.0, self.summary)
        self.get_logger().info(f'Lane paint on {topic}, writing {self.path}')

    def map_pose(self, stamp: Time) -> tuple | None:
        try:
            tf = self.tf_buffer.lookup_transform('map', self.base, stamp)
        except Exception:  # noqa: BLE001 - outside the TF cache or no map yet
            return None
        t = tf.transform
        return t.translation.x, t.translation.y, yaw_of(t.rotation)

    def on_image(self, msg: CompressedImage) -> None:
        start = time.perf_counter()
        img = cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return
        est = self.finder.find(img)
        stamp_ns = msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec
        latency = (time.time_ns() - stamp_ns) / 1e6
        pose = self.map_pose(Time(nanoseconds=stamp_ns)) or self.map_pose(Time())
        self.count += 1
        self.valid += est.valid
        self.ms_sum += (time.perf_counter() - start) * 1000
        out = {
            'stamp_ns': stamp_ns,
            'valid': est.valid,
            'reason': est.reason,
            'sides': est.sides,
            'offset_m': None if not est.valid else round(est.offset_m, 4),
            'heading_deg': None
            if not est.valid
            else round(math.degrees(est.heading_rad), 2),
            'width_m': None
            if not math.isfinite(est.width_m)
            else round(est.width_m, 4),
        }
        out['yellow'] = [[round(y, 4), round(h, 2)] for y, h in yellow_lines(self.finder, img)]
        out['white'] = [[round(y, 4), round(h, 2)] for y, h in white_lines(self.finder, img)]
        self.pub.publish(String(data=json.dumps(out)))
        if self.debug and self.debug_pub.get_subscription_count():
            self.publish_debug(img, est, msg.header, out)
        self.writer.writerow(
            [
                f'{stamp_ns / 1e9:.3f}',
                f'{latency:.0f}',
                int(est.valid),
                est.reason,
                est.sides,
                out['offset_m'] if est.valid else '',
                out['heading_deg'] if est.valid else '',
                out['width_m'] or '',
                *([f'{v:.4f}' for v in pose] if pose else ['', '', '']),
            ]
        )
        self.file.flush()

    def publish_debug(self, img, est, header, out=None) -> None:
        """Draw paint pixels and the detected lane on the camera image."""
        view = img.copy()
        top = self.finder.top_row
        view[top:][paint_mask(img[top:], 40)] = (255, 0, 255)
        proj = self.finder.proj
        x_near, x_far = self.finder.x_range
        cv2.line(
            view,
            (0, proj.row_for(x_far)),
            (view.shape[1], proj.row_for(x_far)),
            (0, 255, 255),
            1,
        )
        if est.valid:
            slope = math.tan(est.heading_rad)
            lines = [(est.offset_m, (0, 255, 0))]
            lines += [
                (v, (0, 0, 255)) for v in (est.left_m, est.right_m) if math.isfinite(v)
            ]
            for y0, colour in lines:
                pts = []
                for x in np.linspace(x_near, x_far, 12):
                    p = proj.ground_to_image @ np.array([x, y0 + slope * x, 1.0])
                    pts.append((int(p[0] / p[2]), int(p[1] / p[2])))
                cv2.polylines(view, [np.array(pts, np.int32)], False, colour, 2)
        # debug_tape: yellow (orange) and white (blue) lines used for matching.
        counts = []
        for kind, colour in (('yellow', (0, 165, 255)), ('white', (255, 120, 0))):
            found = (out or {}).get(kind) or []
            counts.append(f'{kind[0].upper()}{len(found)}')
            for y_ref, hd in found:
                slope = math.tan(math.radians(hd))
                pts = []
                for x in np.linspace(x_near, x_far, 12):
                    p = proj.ground_to_image @ np.array([x, y_ref + slope * (x - 0.30), 1.0])
                    pts.append((int(p[0] / p[2]), int(p[1] / p[2])))
                cv2.polylines(view, [np.array(pts, np.int32)], False, colour, 3)
        cv2.putText(view, ' '.join(counts), (8, view.shape[0] - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        text = (
            f'off {est.offset_m * 100:+.1f}cm hd {math.degrees(est.heading_rad):+.1f}'
            if est.valid
            else est.reason
        )
        cv2.putText(
            view, text, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2
        )
        out = CompressedImage()
        out.header = header
        out.format = 'jpeg'
        out.data = cv2.imencode('.jpg', view, [cv2.IMWRITE_JPEG_QUALITY, 70])[
            1
        ].tobytes()
        self.debug_pub.publish(out)

    def summary(self) -> None:
        if not self.count:
            self.get_logger().info('No camera frames yet')
            return
        self.get_logger().info(
            f'{self.count} frames, valid {100 * self.valid / self.count:.0f}%, '
            f'processing {self.ms_sum / self.count:.1f} ms/frame'
        )


def main() -> None:
    rclpy.init()
    node = LanePaintNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.file.close()


if __name__ == '__main__':
    main()
