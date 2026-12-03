#!/usr/bin/env python3
"""Optional ROS 2 Jazzy Image -> JSON bridge. Relative topics support namespaces."""

import json
import time
from pathlib import Path

import rclpy
from cv_bridge import CvBridge
from onnx_detector import OnnxDetector
from pipeline import LightPipeline
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import String


class LightNode(Node):
    def __init__(self):
        super().__init__('pinky_tail_light_detection')
        model = self.declare_parameter(
            'model',
            str(Path(__file__).resolve().parents[1] / 'models/pinky_light.onnx'),
        ).value
        device = self.declare_parameter('device', 'cpu').value
        config = Path(__file__).resolve().parents[1] / 'models/runtime_config.json'
        settings = json.loads(config.read_text()) if config.exists() else {}
        self.confidence = self.declare_parameter(
            'confidence', float(settings.get('confidence', 0.5))
        ).value
        self.pipeline = LightPipeline(OnnxDetector(model, device, confidence=0.001))
        self.bridge = CvBridge()
        self.publisher = self.create_publisher(String, 'tail_light/detections', 10)
        self.subscription = self.create_subscription(
            Image, 'camera/image_raw', self.image, qos_profile_sensor_data
        )

    def image(self, message):
        stamp = message.header.stamp.sec + message.header.stamp.nanosec / 1e9
        # Images without a timestamp are explicitly marked as receipt-timed.
        record = self.pipeline.process(
            self.bridge.imgmsg_to_cv2(message, 'bgr8'),
            stamp if stamp else time.monotonic(),
        )
        record['detections'] = [
            item
            for item in record['detections']
            if item['confidence'] >= self.confidence
        ]
        record['frame_id'] = message.header.frame_id
        record['timestamp_source'] = 'header' if stamp else 'receipt_monotonic'
        self.publisher.publish(String(data=json.dumps(record)))


def main():
    rclpy.init()
    node = LightNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
