"""RViz trial inputs and drawing-only previews; never publishes motor commands."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image

from .road_boundaries import road_boundary_segments

if TYPE_CHECKING:
    from rclpy.node import Node


def pose_command(message: object, operation: str, now: float) -> dict:
    """Accept fresh planar RViz poses in the drawing frame only."""
    if operation not in ('initial', 'goal'):
        raise ValueError('Unsupported RViz operation')
    if message.header.frame_id != 'track_map':
        raise ValueError('RViz Fixed Frame must be track_map')
    stamp = message.header.stamp.sec + message.header.stamp.nanosec * 1e-9
    if not -0.25 <= now - stamp <= 2.0:
        raise ValueError('RViz pose is stale or future-dated')
    pose = message.pose.pose if operation == 'initial' else message.pose
    position, q = pose.position, pose.orientation
    values = (position.x, position.y, position.z, q.x, q.y, q.z, q.w)
    if not all(math.isfinite(value) for value in values):
        raise ValueError('RViz pose contains non-finite values')
    norm = math.sqrt(q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w)
    if abs(norm - 1.0) > 0.01 or abs(q.x) > 0.001 or abs(q.y) > 0.001:
        raise ValueError('RViz orientation must be a normalized planar quaternion')
    if not (0 <= position.x <= 2.440 and 0 <= position.y <= 2.225):
        raise ValueError('RViz pose must lie within the drawing extent')
    command = {'op': operation, 'x': float(position.x), 'y': float(position.y)}
    if operation == 'initial':
        command['yaw'] = math.atan2(2 * q.w * q.z, q.w * q.w - q.z * q.z)
    return command


def road_preview_data(path: Path) -> tuple[int, int, float, list[int]]:
    """Resample road permissions uniformly; black cells are not measured walls."""
    width, height, resolution = 488, 445, 0.005
    with Image.open(path) as source:
        image = source.convert('L').resize((width, height), Image.Resampling.NEAREST)
        image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        data = [0 if value > 127 else 100 for value in image.getdata()]
    return width, height, resolution, data


class RVizIO:
    """Translate operator inputs and retain drawing previews for late RViz joins."""

    def __init__(
        self, node: Node, maps_dir: Path, submit: Callable[[dict], None]
    ) -> None:
        from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
        from nav_msgs.msg import OccupancyGrid
        from rclpy.qos import DurabilityPolicy, QoSProfile
        from std_msgs.msg import Empty
        from visualization_msgs.msg import MarkerArray

        self.node, self.submit = node, submit
        self.goal_sent = False
        self.subscriptions = [
            node.create_subscription(
                PoseWithCovarianceStamped,
                '/initialpose',
                lambda message: self.accept(message, 'initial'),
                10,
            ),
            node.create_subscription(
                PoseStamped,
                '/amode/goal_pose',
                lambda message: self.accept(message, 'goal'),
                10,
            ),
        ]
        self.subscriptions.append(
            node.create_subscription(
                Empty, '/amode/stop', lambda _: submit({'op': 'stop'}), 10
            )
        )
        self.watchdog = node.create_timer(0.5, self.check_goal_source)
        retained = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.road = node.create_publisher(
            OccupancyGrid, '/amode/road_preview', retained
        )
        self.graph = node.create_publisher(
            MarkerArray, '/amode/graph_markers', retained
        )
        self.publish_road(Path(maps_dir) / 'road_mask.png')
        self.publish_graph(Path(maps_dir) / 'all_lanes_drawing_odom.json')

    def accept(self, message: object, operation: str) -> None:
        try:
            now = self.node.get_clock().now().nanoseconds * 1e-9
            self.submit(pose_command(message, operation, now))
            if operation == 'goal':
                self.goal_sent = True
        except (ValueError, TypeError, RuntimeError) as error:
            self.node.get_logger().warning(f'RViz {operation} rejected: {error}')

    def check_goal_source(self) -> None:
        if self.goal_sent and not self.node.get_publishers_info_by_topic(
            '/amode/goal_pose'
        ):
            self.goal_sent = False
            self.submit({'op': 'stop'})
            self.node.get_logger().warning('RViz goal source disconnected; stopping')

    def publish_road(self, path: Path) -> None:
        from nav_msgs.msg import OccupancyGrid

        width, height, resolution, data = road_preview_data(path)
        message = OccupancyGrid()
        message.header.frame_id = 'track_map'
        message.header.stamp = self.node.get_clock().now().to_msg()
        message.info.width, message.info.height = width, height
        message.info.resolution = resolution
        message.info.origin.orientation.w = 1.0
        message.data = data
        self.road.publish(message)
        self.node.get_logger().info(
            'Published road-permission preview only; not a physical occupancy map.'
        )

    def publish_graph(self, path: Path) -> None:
        from geometry_msgs.msg import Point
        from visualization_msgs.msg import Marker, MarkerArray

        data = json.loads(path.read_text())
        positions = {n['id']: (float(n['x']), float(n['y'])) for n in data['nodes']}
        marker = Marker()
        marker.header.frame_id = 'track_map'
        marker.header.stamp = self.node.get_clock().now().to_msg()
        marker.ns, marker.id = 'drawing_lane_graph', 0
        marker.type, marker.action = Marker.LINE_LIST, Marker.ADD
        marker.pose.orientation.w = 1.0
        marker.scale.x = 0.002
        marker.color.r, marker.color.g = 0.1, 0.75
        marker.color.b, marker.color.a = 1.0, 0.7
        for edge in data['edges']:
            for endpoint in ('start', 'end'):
                x, y = positions[edge[endpoint]]
                marker.points.append(Point(x=x, y=y, z=0.005))
        outline = Marker()
        outline.header = marker.header
        outline.ns, outline.id = 'road_permission_outline', 1
        outline.type, outline.action = Marker.LINE_LIST, Marker.ADD
        outline.pose.orientation.w = 1.0
        outline.scale.x = 0.003
        outline.color.r = outline.color.g = outline.color.b = 1.0
        outline.color.a = 0.9
        for segment in road_boundary_segments(path.with_name('road_mask.png')):
            for x, y in segment:
                outline.points.append(Point(x=x, y=y, z=0.0))
        self.graph.publish(MarkerArray(markers=[marker, outline]))
