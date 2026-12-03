"""Isolated ROS transport smoke using a provided image, never robot commands."""

import json
import time
from pathlib import Path

import cv2
import rclpy
from cv_bridge import CvBridge
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from ros2_light_node import LightNode
from sensor_msgs.msg import Image
from std_msgs.msg import String

R = Path(__file__).resolve().parents[1]
rclpy.init(args=['--ros-args', '-r', '__ns:=/light_smoke'])
node = LightNode()
test = Node('light_smoke_driver')
received = []
pub = test.create_publisher(Image, 'camera/image_raw', 10)
sub = test.create_subscription(
    String, 'tail_light/detections', lambda m: received.append(json.loads(m.data)), 10
)
executor = SingleThreadedExecutor()
executor.add_node(node)
executor.add_node(test)
image = cv2.imread(str(R / 'raw/frames/frame_00000569.jpg'))
bridge = CvBridge()
deadline = time.monotonic() + 8
next_publish = time.monotonic() + 0.5
try:
    while time.monotonic() < deadline:
        executor.spin_once(timeout_sec=0.03)
        if time.monotonic() >= next_publish:
            message = bridge.cv2_to_imgmsg(image, 'bgr8')
            message.header.stamp = test.get_clock().now().to_msg()
            message.header.frame_id = 'provided_test_image'
            pub.publish(message)
            next_publish = time.monotonic() + 0.15
        if any(
            i.get('temporal_state') == 'red_light'
            for q in received
            for i in q['detections']
        ):
            break
    assert received and any(
        i['state'] == 'red_light' for q in received for i in q['detections']
    ), received
    assert not any(q['vehicle_confirmed'] for q in received)
    record = {
        'passed': True,
        'domain': 179,
        'source': 'provided frame 569, no real camera or robot control',
        'messages_received': len(received),
        'last_message': received[-1],
    }
    (R / 'evaluation/ros2_smoke.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps(record, indent=2))
finally:
    executor.shutdown()
    node.destroy_node()
    test.destroy_node()
    rclpy.try_shutdown()
