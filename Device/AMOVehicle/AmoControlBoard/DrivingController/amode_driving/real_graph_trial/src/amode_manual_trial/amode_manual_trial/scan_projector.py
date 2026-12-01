"""Queue scans until their exact acquisition-time transform becomes available."""

import math
import threading
import time
from collections import deque
from typing import Any

import numpy as np
from rclpy.time import Time

from .geometry import scan_points, transform_points


class ScanProjector:
    def __init__(self, node: Any, buffer: Any) -> None:
        self.node, self.buffer = node, buffer
        self.pending = deque(maxlen=8)
        self.lock = threading.Lock()
        self.points = np.empty((0, 2))
        self.valid_at = -math.inf

    def push(self, scan: Any) -> None:
        with self.lock:
            self.pending.append(scan)

    def reset(self) -> None:
        self.valid_at = -math.inf
        self.points = np.empty((0, 2))

    def update(self, anchor: np.ndarray) -> tuple[np.ndarray, str]:
        now = time.monotonic()
        ros_now = self.node.get_clock().now().nanoseconds / 1e9
        with self.lock:
            pending = list(self.pending)
        reason = 'Waiting for scan-time TF'
        for scan in reversed(pending):
            stamp = scan.header.stamp.sec + scan.header.stamp.nanosec / 1e9
            age = ros_now - stamp
            if not -0.1 <= age <= 0.5:
                continue
            try:
                transform = self.buffer.lookup_transform(
                    'odom', scan.header.frame_id, Time.from_msg(scan.header.stamp)
                ).transform
                q = transform.rotation
                yaw = math.atan2(
                    2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)
                )
                in_odom = scan_points(
                    scan.ranges,
                    scan.angle_min,
                    scan.angle_increment,
                    scan.range_min,
                    min(1.5, scan.range_max),
                    [transform.translation.x, transform.translation.y, yaw],
                )
                self.points = transform_points(in_odom, anchor)
                self.valid_at = now - max(0.0, age)
                with self.lock:
                    while self.pending:
                        entry = self.pending[0].header.stamp
                        if entry.sec + entry.nanosec / 1e9 > stamp:
                            break
                        self.pending.popleft()
                break
            except Exception as error:
                reason = 'Scan-time TF unavailable: ' + str(error)[:100]
        if now - self.valid_at > 0.5:
            return self.points, reason
        return self.points, ''
