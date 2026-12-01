"""ROS 2 node: plan a lane-centreline path from the current pose and follow it."""

import math
from pathlib import Path

import rclpy
from ament_index_python.packages import get_package_share_directory
from geometry_msgs.msg import PoseStamped
from nav2_msgs.action import FollowPath
from nav_msgs.msg import Path as PathMsg
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.time import Time
from tf2_ros import Buffer, TransformListener

from amode_driving import lane_graph as lg


def yaw_of(q) -> float:
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def default_graph() -> str:
    share = Path(get_package_share_directory('amode_driving'))
    return str(share / 'config' / 'lane_graph.geojson')


class LanePlanner(Node):
    """Plan on the lane graph; send FollowPath only when dry_run is false."""

    def __init__(self) -> None:
        super().__init__('lane_planner')
        params = {
            'graph': default_graph(),
            'dry_run': True,  # Motion stays disabled unless explicitly enabled.
            'reverse_graph': True,  # AMoDE direction: top-left to bottom.
            'start_max_dist': 0.10,
            'goal_max_dist': 0.15,
            'start_heading_tol_deg': 60.0,
            'goal_heading_tol_deg': 90.0,
            'lane_change_penalty': 0.30,
            'step': 0.02,
            'xte_warn': 0.03,
            'xte_stop': 0.05,
            'xte_stop_time': 0.5,
        }
        for name, value in params.items():
            self.declare_parameter(name, value)
        self.p = {name: self.get_parameter(name).value for name in params}
        self.graph = lg.LaneGraph.from_geojson(
            Path(self.p['graph']),
            reverse=self.p['reverse_graph'],
            lane_change_penalty_m=self.p['lane_change_penalty'],
        )
        self.tf = Buffer()
        TransformListener(self.tf, self)
        # /goal_pose is also consumed by bt_navigator, so use a dedicated topic.
        self.create_subscription(PoseStamped, '/lane_goal', self.on_goal, 10)
        self.pub = self.create_publisher(PathMsg, '/lane_path', 10)
        self.client = ActionClient(self, FollowPath, 'follow_path')
        self.goal_handle = None
        self.points: list[tuple[float, float]] = []
        self.create_timer(0.1, self.on_timer)
        g = self.graph
        self.get_logger().info(
            f'Lane graph: {len(g.nodes)} nodes, {g.edge_count} edges '
            f'({g.edge_count - g.lane_change_count} lane, '
            f'{g.lane_change_count} lane change), dry_run={self.p["dry_run"]}, '
            f'reverse={self.p["reverse_graph"]}'
        )

    def robot_pose(self) -> tuple[float, float, float] | None:
        try:
            t = self.tf.lookup_transform(
                'map', 'base_footprint', Time(), timeout=Duration(seconds=0.2)
            )
        except Exception as exc:  # noqa: BLE001 - any TF failure means no pose
            self.get_logger().warn(f'map->base_footprint unavailable: {exc}')
            return None
        tr = t.transform
        return tr.translation.x, tr.translation.y, yaw_of(tr.rotation)

    def on_goal(self, msg: PoseStamped) -> None:
        pose = self.robot_pose()
        if pose is None:
            return
        x, y, th = pose
        goal_xy = (msg.pose.position.x, msg.pose.position.y)
        start = self.graph.snap(
            (x, y),
            th,
            self.p['start_max_dist'],
            math.radians(self.p['start_heading_tol_deg']),
        )
        if start is None:
            self.get_logger().error(
                f'No start lane within {self.p["start_max_dist"]:.2f} m matching '
                f'robot ({x:.3f}, {y:.3f}, {math.degrees(th):.0f} deg)'
            )
            return
        goal = self.graph.snap(
            goal_xy,
            yaw_of(msg.pose.orientation),
            self.p['goal_max_dist'],
            math.radians(self.p['goal_heading_tol_deg']),
        )
        if goal is None:
            self.get_logger().error(
                f'No goal lane within {self.p["goal_max_dist"]:.2f} m matching the '
                'arrow direction'
            )
            return
        raw = self.graph.plan((x, y), start, goal)
        if raw is None:
            self.get_logger().error(f'No route {start.end} -> {goal.start}')
            return
        self.points = lg.densify(raw, self.p['step'])
        path = self.to_path(self.points)
        self.pub.publish(path)
        self.get_logger().info(
            f'Path {lg.path_length(self.points):.2f} m, {len(self.points)} points, '
            f'start offset {start.distance_m * 100:.1f} cm, '
            f'goal offset {goal.distance_m * 100:.1f} cm'
        )
        if not self.p['dry_run']:
            self.send(path)

    def to_path(self, points: list[tuple[float, float]]) -> PathMsg:
        path = PathMsg()
        path.header.frame_id = 'map'
        path.header.stamp = self.get_clock().now().to_msg()
        for (px, py), th in zip(points, lg.headings(points), strict=True):
            ps = PoseStamped()
            ps.header = path.header
            ps.pose.position.x, ps.pose.position.y = px, py
            ps.pose.orientation.z = math.sin(th / 2)
            ps.pose.orientation.w = math.cos(th / 2)
            path.poses.append(ps)
        return path

    def send(self, path: PathMsg) -> None:
        if not self.client.wait_for_server(timeout_sec=2.0):
            self.get_logger().error('follow_path action server unavailable')
            return
        goal = FollowPath.Goal()
        goal.path = path
        goal.controller_id = 'FollowPath'
        goal.goal_checker_id = 'general_goal_checker'
        self.client.send_goal_async(goal).add_done_callback(self.on_accept)

    def on_accept(self, future) -> None:
        handle = future.result()
        if not handle.accepted:
            self.get_logger().error('FollowPath rejected')
            return
        self.goal_handle, self.seg, self.over_since = handle, 0, None
        self.max_e, self.sum_e2, self.n_e = 0.0, 0.0, 0
        handle.get_result_async().add_done_callback(self.on_result)

    def on_result(self, future) -> None:
        rms = math.sqrt(self.sum_e2 / self.n_e) if self.n_e else 0.0
        self.get_logger().info(
            f'Finished status={future.result().status} (4=succeeded) | max '
            f'{self.max_e * 100:.1f} cm, RMS {rms * 100:.1f} cm'
        )
        self.goal_handle = None

    def on_timer(self) -> None:
        if self.goal_handle is None or len(self.points) < 2:
            return
        pose = self.robot_pose()
        if pose is None:
            return
        e, self.seg = lg.cross_track(pose[:2], self.points, self.seg)
        self.max_e = max(self.max_e, e)
        self.sum_e2, self.n_e = self.sum_e2 + e * e, self.n_e + 1
        now = self.get_clock().now()
        if e <= self.p['xte_stop']:
            self.over_since = None
            if e > self.p['xte_warn']:
                self.get_logger().warn(
                    f'Cross-track {e * 100:.1f} cm', throttle_duration_sec=1.0
                )
            return
        if self.over_since is None:
            self.over_since = now
        elif (now - self.over_since).nanoseconds * 1e-9 >= self.p['xte_stop_time']:
            self.get_logger().error(f'Cross-track {e * 100:.1f} cm sustained; stopping')
            self.goal_handle.cancel_goal_async()
            self.goal_handle = None


def main() -> None:
    rclpy.init()
    rclpy.spin(LanePlanner())


if __name__ == '__main__':
    main()
