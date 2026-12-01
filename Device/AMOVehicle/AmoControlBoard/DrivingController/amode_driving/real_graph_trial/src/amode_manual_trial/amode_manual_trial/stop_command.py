"""Send an unlatched stop request; never publish a motor command."""

import time

import rclpy
from std_msgs.msg import Empty


def main() -> None:
    rclpy.init()
    node = rclpy.create_node('amode_trial_stop_request')
    publisher = node.create_publisher(Empty, '/amode/stop', 1)
    end = time.monotonic() + 2.0
    while publisher.get_subscription_count() == 0 and time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.05)
    if publisher.get_subscription_count() == 0:
        node.get_logger().error('Trial manager is not connected')
    else:
        publisher.publish(Empty())
        publisher.wait_for_all_acked(rclpy.duration.Duration(seconds=1.0))
        print('Stop request delivered; check odometry for actual standstill.')
    node.destroy_node()
    rclpy.shutdown()
