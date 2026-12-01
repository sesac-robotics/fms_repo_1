"""Extend the unchanged vendor base with command and supported-motor watchdogs."""

import json
import signal
import threading
import time

import rclpy
from geometry_msgs.msg import Twist
from pinky_bringup.bringup import Pinky
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup
from rclpy.clock import Clock, ClockType
from rclpy.executors import MultiThreadedExecutor
from rclpy.signals import SignalHandlerOptions
from std_msgs.msg import String

from .base_safety import BaseDeadman, check_bus_watchdog, configure_bus_watchdog


class TrialBase(Pinky):
    """Stop directly through the SDK when the ROS command source disappears."""

    def __init__(self) -> None:
        self.deadman = BaseDeadman()
        self.driver_lock = threading.RLock()
        try:
            super().__init__()
            if not self.is_initialized:
                raise RuntimeError('Vendor base initialization failed')
            self.raw_rpm = self.driver.set_double_rpm
            self.driver.set_double_rpm = self.checked_rpm
            self.destroy_subscription(self.twist_sub)
            self.twist_sub = self.create_subscription(
                Twist, 'cmd_vel', self.twist_callback, 1
            )
            self.status = self.create_publisher(
                String, '/amode/base_watchdog_status', 1
            )
            self.steady = Clock(clock_type=ClockType.STEADY_TIME)
            self.watchdog_group = MutuallyExclusiveCallbackGroup()
            self.create_timer(
                0.05,
                self.watchdog,
                callback_group=self.watchdog_group,
                clock=self.steady,
            )
            self.last_bus_check = time.monotonic()
            self.motor_report = configure_bus_watchdog(self.driver)
            self.get_logger().info(
                'Verified RAM bus watchdog: ' + str(self.motor_report)
            )
        except BaseException:
            if hasattr(self, 'driver'):
                self.driver.terminate()
            self.destroy_node()
            raise

    def checked_rpm(self, left: float, right: float) -> bool:
        with self.driver_lock:
            try:
                success = self.raw_rpm(left, right)
            except Exception:
                success = False
            if not success:
                first = not self.deadman.failure
                self.deadman.fail('motor_command_write_failed; restart base')
                if first:
                    self.get_logger().error(self.deadman.failure)
            return success

    def twist_callback(self, message: Twist) -> None:
        components = (
            message.linear.x,
            message.linear.y,
            message.linear.z,
            message.angular.x,
            message.angular.y,
            message.angular.z,
        )
        with self.driver_lock:
            if self.deadman.receive(components, time.monotonic()):
                super().twist_callback(message)
            else:
                self.driver.set_double_rpm(0.0, 0.0)

    def update_and_publish(self) -> None:
        with self.driver_lock:
            if self.deadman.failure:
                self.driver.set_double_rpm(0.0, 0.0)
                return
            super().update_and_publish()

    def watchdog(self) -> None:
        with self.driver_lock:
            now = time.monotonic()
            if not self.deadman.failure and now - self.last_bus_check >= 0.1:
                self.last_bus_check = now
                try:
                    if not check_bus_watchdog(self.driver):
                        self.deadman.fail('hardware_watchdog_tripped; restart base')
                except Exception:
                    # Verify a transient read once more; never clear a motor trip.
                    try:
                        if not check_bus_watchdog(self.driver):
                            self.deadman.fail('hardware_watchdog_tripped; restart base')
                    except Exception:
                        self.deadman.fail('hardware_watchdog_read_failed; restart base')
            now = time.monotonic()
            reason = self.deadman.reason(now)
            if reason != 'ready':
                self.driver.set_double_rpm(0.0, 0.0)
            self.status.publish(
                String(
                    data=json.dumps(
                        {
                            'ready': reason == 'ready',
                            'reason': reason,
                            'command_age': None
                            if self.deadman.last is None
                            else (now - self.deadman.last),
                            'motors': self.motor_report,
                            'command_timeout': self.deadman.timeout,
                        }
                    )
                )
            )

    def close(self) -> None:
        with self.driver_lock:
            self.deadman.fail('base_shutdown')
            self.driver.terminate()


def main() -> None:
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    executor = MultiThreadedExecutor(num_threads=2)
    node = None

    def interrupted(_signal: int, _frame: object) -> None:
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGTERM, interrupted)
    previous_int = signal.signal(signal.SIGINT, interrupted)
    try:
        node = TrialBase()
        executor.add_node(node)
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        executor.shutdown(timeout_sec=1.0)
        if node is not None:
            node.close()
            node.destroy_node()
        signal.signal(signal.SIGTERM, previous)
        signal.signal(signal.SIGINT, previous_int)
        if rclpy.ok():
            rclpy.shutdown()
