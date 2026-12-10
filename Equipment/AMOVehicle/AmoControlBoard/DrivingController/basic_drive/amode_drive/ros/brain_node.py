"""Laptop driving brain: vision lane + map + LiDAR + signals -> /amode/cmd_vel.

Runs next to the vision stack (same container, same ROS domain as the robot).
Motion needs the Pinky guard to be armed; this node only publishes commands.

    python3 -m amode_drive.ros.brain_node --ros-args -p scenario:=F1
"""

from __future__ import annotations

import json
import math

import rclpy
from amode_map.export import to_dict
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry, Path
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan
from std_msgs.msg import Bool, String

from amode_drive import commands
from amode_drive.brain import Brain, BrainConfig, Sense
from amode_drive.lidar import scan_points
from amode_drive.plan import DriveMap
from amode_drive.ros.convert import OdomHistory, path_msg, pose_of, stamp_s, to_odom, xy
from amode_drive.scenarios import SCENARIOS
from amode_drive.signals import heads_for, parse, phase_at
from amode_drive.testroads import prepare

PARAMS = {
    'vehicle': 'pinky_1',
    'scenario': 'none',  # F1..F5 to start at once; none: wait for a command.
    'map_json': '',  # Empty: build the F-17 map from the amode_map package.
    'odom_topic': '/odom',
    'scan_topic': '/scan',
    'lane_topic': '',  # Default /<vehicle>/v6/planning/local_path
    'odom_frame': 'odom',
    'base_frame': 'base_footprint',
    'signals': 'auto',  # auto, signal, stop_and_go, sim
    'signals_topic': '/amode/signals',
    'cmd_topic': '/amode/cmd_vel',
    'scan_x': 0.0,
    'scan_y': 0.0,
    'scan_yaw': 0.0,
    'rate_hz': 20.0,
}


class BrainNode(Node):
    def __init__(self) -> None:
        super().__init__('amode_drive_brain')
        p = {k: self.declare_parameter(k, v).value for k, v in PARAMS.items()}
        self.p = p
        self.doc = json.load(open(p['map_json'])) if p['map_json'] else to_dict()
        self.full = self.dmap = DriveMap(self.doc)
        mode = 'auto' if p['signals'] == 'sim' else p['signals']
        self.brain = Brain(self.dmap, BrainConfig(gate_mode=mode))
        self.odom = OdomHistory()
        self.lane, self.lane_t = None, -math.inf
        self.scan, self.heads, self.heads_t = None, {}, -math.inf
        self.t0 = self.now()
        v6 = f'/{p["vehicle"]}/v6'
        lane_topic = p['lane_topic'] or f'{v6}/planning/local_path'
        self.cmd = self.create_publisher(Twist, p['cmd_topic'], 10)
        self.route = self.create_publisher(
            Path, f'{v6}/planning/approved_odom_route', 1
        )
        self.estop = self.create_publisher(Bool, f'{v6}/control/emergency_stop', 1)
        self.status = self.create_publisher(String, '/amode/drive_status', 1)
        sd = qos_profile_sensor_data
        self.create_subscription(Odometry, p['odom_topic'], self.on_odom, sd)
        self.create_subscription(LaserScan, p['scan_topic'], self.on_scan, sd)
        self.create_subscription(String, p['signals_topic'], self.on_signals, 10)
        self.create_subscription(String, '/amode/mission', self.on_mission, 10)
        self._lane_sub(lane_topic)
        self.create_timer(1.0 / p['rate_hz'], self.tick)
        self.create_timer(0.5, self.publish_route)
        self.last, self.odom_seen = None, -math.inf
        start = {'cmd': 'start', 'scenario': p['scenario']}
        auto = p['scenario'] not in ('', 'none')
        self.pending = commands.parse(json.dumps(start)) if auto else None
        self.get_logger().info(f'lane input {lane_topic}; motion needs the armed guard')

    def now(self) -> float:
        return self.get_clock().now().nanoseconds * 1e-9

    def _lane_sub(self, topic: str) -> None:
        try:
            from amode_vision_msgs.msg import LocalPath
        except ImportError:
            self.get_logger().error('amode_vision_msgs missing: map-only driving')
            return
        self.create_subscription(LocalPath, topic, self.on_lane, 10)

    def on_odom(self, msg: Odometry) -> None:
        self.odom.add(stamp_s(msg.header.stamp), pose_of(msg.pose.pose))
        self.odom_seen = self.now()  # Arrival time: robot and laptop clocks differ.

    def on_scan(self, msg: LaserScan) -> None:
        mount = (self.p['scan_x'], self.p['scan_y'], self.p['scan_yaw'])
        self.scan = scan_points(list(msg.ranges), msg.angle_min, msg.angle_increment,
                                mount, max(msg.range_min, 0.05), msg.range_max)  # fmt: skip

    def on_lane(self, msg) -> None:
        if not msg.valid or len(msg.points) < 3:
            return
        pts = [xy(q) for q in msg.points]
        base = self.odom.at(stamp_s(msg.header.stamp))
        frame = msg.header.frame_id.lstrip('/')
        if frame.endswith(self.p['base_frame']):
            frame = 'base'
        odom = to_odom(pts, 'base' if frame == 'base' else frame,
                       self.p['odom_frame'], base)  # fmt: skip
        if odom is not None:
            self.lane, self.lane_t = odom, self.now()

    def on_signals(self, msg: String) -> None:
        heads = parse(msg.data, self.dmap.phases)
        if heads:
            self.heads, self.heads_t = heads, self.now()

    def on_mission(self, msg: String) -> None:
        try:
            self.pending = commands.parse(msg.data, frozenset(self.dmap.graph.lanes))
        except ValueError as e:
            self.get_logger().error(f'mission refused: {e}')

    def _apply(self, odom) -> None:
        c, self.pending = self.pending, None
        if c.cmd == 'start':
            sc = SCENARIOS.get(c.name)
            self.dmap, stops = self.full, list(c.stops)
            if sc is not None and sc.road:  # A test road: drive on its cut map.
                self.dmap, stops, _ = prepare(sc, self.doc)
            self.brain = Brain(self.dmap, self.brain.config)
            self.brain.start(stops, odom, c.name)
            self.get_logger().info(f'start {c.name}: robot must be at {stops[0]}')
        elif c.cmd in ('stop', 'resume'):
            self.brain.hold(c.cmd == 'stop')
        elif c.cmd == 'close' and self.brain.mission:
            pose = self.brain.loc.to_map(odom)
            if not self.brain.mission.close(c.lanes, pose):
                self.get_logger().error('no route around the closed lanes')
        elif c.cmd == 'cancel':
            self.brain = Brain(self.dmap, self.brain.config)

    def tick(self) -> None:
        odom = self.odom.latest
        if odom is None:
            return self.cmd.publish(Twist())
        if self.pending is not None:
            self._apply(odom)
        t = self.now()
        if self.p['signals'] == 'sim':
            self.heads, self.heads_t = (
                heads_for(phase_at(t - self.t0), self.dmap.phases),
                t,
            )
        old = t - self.odom_seen > 0.3
        sense = Sense(
            t, odom, self.lane, self.lane_t, self.scan, self.heads, self.heads_t
        )
        out = self.brain.step(sense)
        self.last = out
        twist = Twist()
        if not old:  # Stale odometry: send zero, never extrapolate.
            twist.linear.x, twist.angular.z = out.v, out.w
        self.cmd.publish(twist)
        self.estop.publish(Bool(data=out.estop))
        info = {'state': out.state, 'source': out.source, 'v': round(out.v, 3),
                'w': round(out.w, 3), 'odom_stale': old, **out.info}  # fmt: skip
        if self.brain.mission:
            info['mission'] = self.brain.mission.name
        self.status.publish(String(data=json.dumps(info)))

    def publish_route(self) -> None:
        if self.last is not None and self.last.route_odom:
            stamp = self.get_clock().now().to_msg()
            self.route.publish(
                path_msg(self.last.route_odom, self.p['odom_frame'], stamp)
            )


def main() -> None:
    rclpy.init()
    node = BrainNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.cmd.publish(Twist())
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
