"""ROS 2 node: plan a lane-centreline path from the current pose and follow it.

With vision_shift on, the camera lane estimate slowly shifts the path sideways
to undo the sideways error of the pose estimate (see lane_shift), and the
shifted path is re-sent to the controller. The controller still does all the
steering.
"""

import json
import math
import time
from pathlib import Path

import numpy as np
import rclpy
from ament_index_python.packages import get_package_share_directory
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
from nav2_msgs.action import FollowPath
from nav_msgs.msg import Path as PathMsg
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import String
from tf2_ros import Buffer, TransformListener

from amode_driving import lane_graph as lg
from amode_driving.lane_shift import ShiftConfig, ShiftFilter, YawFix, shifted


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
            'vision_shift': True,
            'shift_period_s': 1.0,  # Re-send the path at most this often.
            'shift_min_change': 0.01,  # Re-send only when the shift moved this much.
            'shift_max_step': 0.01,  # Move the sent path at most this much per send.
            'tape_map': str(Path.home() / 'maps' / 'tape_map_slam.json'),
            'vision_heading_fix': True,  # Reset AMCL heading from the tape lines.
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
        self.points: list[tuple[float, float]] = []  # Path being followed.
        self.raw: list[tuple[float, float]] = []  # Unshifted lane centre.
        self.raw_seg = 0
        self.shift_cfg = ShiftConfig()
        for name, value in vars(self.shift_cfg).items():
            setattr(
                self.shift_cfg,
                name,
                self.declare_parameter(f'shift_{name}', value).value,
            )
        self.shift = ShiftFilter(self.shift_cfg)
        self.tape = None
        tape_path = Path(self.p['tape_map'])
        if tape_path.is_file():
            self.tape = np.array(json.loads(tape_path.read_text())['points'], float)
            self.get_logger().info(f'Tape map: {len(self.tape)} points')
        else:
            self.get_logger().warn(f'No tape map at {tape_path}; centre mode only')
        self.yaw_fix = YawFix(self.shift_cfg)
        self.init_pub = self.create_publisher(PoseWithCovarianceStamped, '/initialpose', 10)
        self.sent_shift = 0.0
        self.last_send = 0.0
        self.new_goal = False
        if self.p['vision_shift']:
            self.create_subscription(String, '/lane_paint/estimate', self.on_est, 10)
            self.create_timer(0.2, self.on_shift_timer)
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
        self.raw = lg.densify(raw, self.p['step'])
        self.raw_seg = 0
        self.shift = ShiftFilter(self.shift_cfg)
        self.sent_shift = 0.0
        self.points = self.raw
        path = self.to_path(self.points)
        self.pub.publish(path)
        self.get_logger().info(
            f'Path {lg.path_length(self.points):.2f} m, {len(self.points)} points, '
            f'start offset {start.distance_m * 100:.1f} cm, '
            f'goal offset {goal.distance_m * 100:.1f} cm'
        )
        if not self.p['dry_run']:
            self.new_goal = True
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
        if self.new_goal:  # A re-sent (shifted) path keeps the run statistics.
            self.seg, self.over_since = 0, None
            self.max_e, self.sum_e2, self.n_e = 0.0, 0.0, 0
            self.new_goal = False
        self.goal_handle = handle
        handle.get_result_async().add_done_callback(
            lambda f, h=handle: self.on_result(f, h)
        )

    def on_result(self, future, handle) -> None:
        if handle is not self.goal_handle:
            return  # Replaced by a re-sent path; the run continues.
        rms = math.sqrt(self.sum_e2 / self.n_e) if self.n_e else 0.0
        self.get_logger().info(
            f'Finished status={future.result().status} (4=succeeded) | max '
            f'{self.max_e * 100:.1f} cm, RMS {rms * 100:.1f} cm'
        )
        self.goal_handle = None

    def on_est(self, msg: String) -> None:
        if self.goal_handle is None or len(self.raw) < 2:
            return
        pose = self.robot_pose()
        if pose is None:
            return
        now = time.monotonic()
        _, self.raw_seg = lg.cross_track(pose[:2], self.raw, self.raw_seg)
        self.shift.update(
            now, json.loads(msg.data), pose, self.raw, self.raw_seg, self.tape
        )
        eps = self.shift.yaw_err
        if eps is None or not self.p['vision_heading_fix']:
            return
        fix = self.yaw_fix.update(now, eps)
        if fix is not None:
            self.reset_heading(pose, fix)

    def reset_heading(self, pose: tuple[float, float, float], fix: float) -> None:
        """Re-initialise AMCL at the same position with the heading corrected."""
        x, y, th = pose
        th -= fix
        msg = PoseWithCovarianceStamped()
        msg.header.frame_id = 'map'
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.pose.pose.position.x, msg.pose.pose.position.y = x, y
        msg.pose.pose.orientation.z = math.sin(th / 2)
        msg.pose.pose.orientation.w = math.cos(th / 2)
        cov = [0.0] * 36
        cov[0] = cov[7] = 0.02**2
        cov[35] = math.radians(1.5) ** 2
        msg.pose.covariance = cov
        self.init_pub.publish(msg)
        self.get_logger().info(
            f'Vision heading fix {-math.degrees(fix):+.1f} deg (AMCL reset)'
        )

    def on_shift_timer(self) -> None:
        if self.goal_handle is None or len(self.raw) < 2:
            return
        now = time.monotonic()
        self.shift.decay(now)
        step = self.p['shift_max_step']
        s = max(self.sent_shift - step, min(self.sent_shift + step, self.shift.shift))
        if (
            now - self.last_send < self.p['shift_period_s']
            or abs(s - self.sent_shift) < self.p['shift_min_change']
        ):
            return
        self.last_send, self.sent_shift = now, s
        self.points = shifted(self.raw, s)
        ahead = self.points[max(0, self.raw_seg - 2) :]
        if len(ahead) < 2:
            return
        self.seg = 0
        self.points = ahead
        u = self.shift.used
        self.get_logger().info(
            f'Vision shift {s * 100:+.1f} cm (path re-sent; frames used: '
            f'tape {u["tape"]}, centre {u["centre"]})'
        )
        self.send(self.to_path(ahead))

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
