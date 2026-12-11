#!/usr/bin/env python3
"""RViz 2D Goal Pose -> lane keeping until that point, then stop (basic_drive, no map).

Uses the team's basic_drive brain as it is, only through its mission topic:
  goal received   -> /amode/mission {"cmd": "start", "scenario": "LK5"}  (follow the seen lane)
  goal reached    -> /amode/mission {"cmd": "stop"}                      (brain holds, V6 e-stop)
The goal may be given in the odom frame, or in the map frame when localization runs
(AMCL map->odom TF): it is turned into odom once, when received. The robot keeps to
its lane, so it cannot drive onto a point beside the lane: it stops where it comes
closest to the goal (within reach_m), or when the goal is reached (stop_m).

    python3 goal_stop.py [--scenario LK5] [--stop-m 0.05] [--reach-m 0.30]
Motion still needs the Pinky guard to be armed by the operator.

Map goals (default, --scenario auto): the goal may be given in the SLAM map
(AMCL map->odom) or in odom. The direction picks the team's vision-only run:
goal more than --side-m to the left -> V2L, to the right -> V2R, else LK5.
V2L/V2R keep the seen lane (curves included); at a stop line they stop, then
turn left/right across the junction, then keep the exit lane. goal_stop stops
the robot on the goal (reached, or closest point passed within --reach-m), or
ends the run when the brain has stood still --idle-end-s.

Test road T2 (--road T2, tape layout of amode-testroads-A4 page 2):
place the robot at "T2R·T2L 시작" (lane centre, facing the stop line). RViz shows
the tape and the two end points (Fixed Frame odom, MarkerArray
/amode/testroad_markers) drawn from where the robot stands. A 2D Goal Pose near
the upper-left point starts T2L, near the upper-right point T2R (the team's
scenarios: stop at the line, turn, stop on that point). The drawing is frozen
while a run is active and follows the robot again after it.
With --vision the runs are the team's map-free V2L/V2R instead (vision lanes,
stop line seen by the camera, the turn laid in odom from the lane just kept;
start PC 2 with ~/amode_pc/laptop_vision.sh so the turn radii are the T2 ones),
and goal_stop stops the robot on the point (reached, or closest point passed).

Board crossing (--road BOARD, implies --vision): the printed F-17 board's
T-junction, north approach (yellow centre line on the left; left turn to the
east road, right turn to the west road), geometry from the team map
(maps/amode_map/f17_roads.py). Place the robot in the north approach lane facing
the stop line. The drawing and both end points are laid from the stop line:
first estimated --line-ahead m in front of the robot, then moved onto the stop
line the camera reports on /amode/stop_line (median of the latest sightings,
until the turn begins). Start PC 2 with ~/amode_pc/laptop_vision.sh (board turn
radii; exit lane kept long enough for goal_stop to stop on the point).

Recording (on by default, --no-record to turn off): from each accepted goal until
2 s after GOAL STOP, the lane debug image (--video-topic) is written to
~/amode_runs/goal_<date>_<time>.mp4 with the drive status printed on it.
The debug image comes from the laptop container, so run this with
FASTDDS_BUILTIN_TRANSPORTS=UDPv4 (same as for the mission topic).
"""

import argparse
import json
import math
import statistics
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import rclpy
import rclpy.time
from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import Odometry
from sensor_msgs.msg import Image
from visualization_msgs.msg import Marker, MarkerArray
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from std_msgs.msg import String
from tf2_ros import Buffer, TransformListener

try:
    import cv2
    import numpy as np
except ImportError:  # recording is optional; driving does not need it
    cv2 = None


# T2 tape road, metres, origin lower-left of the tape area, y up (testroads.t2).
T2_START = (0.80, 0.05)  # robot centre at the start, facing +y
T2_TARGETS = {'T2L': (0.10, 1.05), 'T2R': (1.30, 0.85)}
H = 0.0975  # half lane width


def _arc(c, r, a0, a1, n=24):
    return [(c[0] + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             c[1] + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


T2_SOLID = [
    [(0.8 - H, 0.0), (0.8 - H, 0.6)], [(0.8 + H, 0.0), (0.8 + H, 0.6)],  # entry
    [(1.05, 0.85 - H), (1.4, 0.85 - H)], [(1.05, 0.85 + H), (1.4, 0.85 + H)],  # right exit
    [(0.0, 1.05 - H), (0.35, 1.05 - H)], [(0.0, 1.05 + H), (0.35, 1.05 + H)],  # left exit
]
T2_STOP = [(0.8 - H, 0.6), (0.8 + H, 0.6)]
T2_DOTTED = [_arc((1.05, 0.6), 0.25 + d, 180, 90) for d in (H, -H)] + \
            [_arc((0.35, 0.6), 0.45 + d, 0, 90) for d in (H, -H)]


# Board north approach in the stop-line frame: metres, x forward (south on the
# board), y left (east); origin = stop line near edge on the lane centre.
# From maps/amode_map/f17_roads.py: right turn r 247.5 starting 7.5 mm before the
# line; left turn straight to 142.5 mm, then r 292.5; exits 195 mm wide.
BH = 0.0975
BOARD_TARGETS = {'T2L': (0.435, 0.4925), 'T2R': (0.240, -0.4975)}  # 0.20 / 0.25 m into the exit lanes
BOARD_SOLID = [
    [(-0.60, -BH), (0.0, -BH)],                     # approach right edge
    [(0.24 - BH, -0.0975), (0.24 - BH, -0.75)],     # west road: near edge of the exit lane
    [(0.24 + BH, -0.0975), (0.24 + BH, -0.75)],     # west road: far edge (centre line)
    [(0.435 - BH, 0.2925), (0.435 - BH, 0.60)],     # east road: centre line side
    [(0.435 + BH, 0.2925), (0.435 + BH, 0.60)],     # east road: far edge
]
BOARD_YELLOW = [[(-0.60, BH), (0.0, BH)]]           # approach centre line
BOARD_STOP = [(0.0, -BH), (0.0, BH)]
BOARD_BOX = [(0.1425, -0.0975), (0.1425, 0.2925), (0.5325, 0.2925), (0.5325, -0.0975), (0.1425, -0.0975)]
BOARD_PATHS = [  # lane-centre turn paths (dotted)
    [(-0.0075 + 0.2475 * math.sin(math.radians(a)), -0.2475 + 0.2475 * math.cos(math.radians(a)))
     for a in range(0, 91, 5)],
    [(-0.0075, 0.0), (0.1425, 0.0)] +
    [(0.1425 + 0.2925 * math.sin(math.radians(a)), 0.2925 - 0.2925 * math.cos(math.radians(a)))
     for a in range(0, 91, 5)],
]


def yaw_of(q) -> float:
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


class GoalStop(Node):
    def __init__(self, a) -> None:
        super().__init__('goal_stop')
        self.a = a
        self.pose = None
        self.goal = None
        self.best = math.inf
        self.tf = Buffer()
        self.tfl = TransformListener(self.tf, self)
        self.mission = self.create_publisher(String, '/amode/mission', 10)
        self.create_subscription(Odometry, '/odom', self.on_odom, qos_profile_sensor_data)
        self.create_subscription(PoseStamped, '/goal_pose', self.on_goal, 10)
        self.create_subscription(String, '/amode/drive_status', self.on_status, 10)
        self.road = a.road
        self.anchor = None  # odom pose of the T2 start while a run is active
        self.run = None  # 'T2L' / 'T2R' while running
        self.run_active = False  # the brain has reported this run driving
        self.still_since = None
        self.markers = self.create_publisher(MarkerArray, '/amode/testroad_markers', 1)
        if self.road == 'BOARD':
            a.vision = True
        self.line_hits = deque(maxlen=7)  # (t, x, y, yaw): stop line near edge, odom
        self.line_anchor = None  # stop-line frame in odom while a board run is active
        self.frozen = False  # the turn has begun: the frame no longer moves
        self.create_subscription(String, '/amode/stop_line', self.on_stop_line, 10)
        if self.road:
            self.create_timer(0.5, self.draw)
        self.create_timer(0.05, self.tick)
        self.status = {}
        self.video = None  # cv2.VideoWriter while recording
        self.video_sub = None
        self.video_path = None
        self.video_frames = 0
        self.video_t0 = 0.0
        self.video_until = None  # wall time to stop after GOAL STOP
        if a.record and cv2 is None:
            self.get_logger().warn('python3-opencv not found: recording off')
            a.record = False
        if self.road == 'BOARD':
            self.get_logger().info('BOARD mode (vision only): robot in the north approach lane facing the stop line, '
                                   'RViz Fixed Frame odom; 2D Goal Pose near T2L (left turn, east road) or '
                                   'T2R (right turn, west road)')
        elif self.road:
            self.get_logger().info('T2 mode: place the robot at the T2 start, RViz Fixed Frame odom, '
                                   'then 2D Goal Pose near the upper-left (T2L) or upper-right (T2R) point')
        self.get_logger().info(f'Waiting for an RViz 2D Goal Pose (Fixed Frame map or odom); scenario '
                               f'{"T2L/T2R by the goal" if self.road else a.scenario}'
                               + (f'; recording {a.video_topic} -> {a.video_dir}' if a.record else ''))

    def send(self, data: dict) -> None:
        self.mission.publish(String(data=json.dumps(data)))

    def on_status(self, m: String) -> None:
        try:
            self.status = json.loads(m.data)
        except ValueError:
            return
        st = self.status
        if (self.road == 'BOARD' and self.run and not self.frozen
                and (st.get('state') == 'turn' or st.get('src') == 'turn')):
            self.board_freeze('turn begun')

    # ---- recording -------------------------------------------------------
    def rec_start(self) -> None:
        if not self.a.record:
            return
        self.rec_stop()
        d = Path(self.a.video_dir).expanduser()
        d.mkdir(parents=True, exist_ok=True)
        self.video_path = d / f'goal_{datetime.now():%Y%m%d_%H%M%S}.mp4'
        self.video, self.video_frames, self.video_until = None, 0, None
        self.video_t0 = time.monotonic()
        self.video_sub = self.create_subscription(Image, self.a.video_topic, self.on_image,
                                                  qos_profile_sensor_data)
        self.get_logger().info(f'REC start -> {self.video_path}')

    def rec_stop(self) -> None:
        if self.video_sub is not None:
            self.destroy_subscription(self.video_sub)
            self.video_sub = None
        if self.video is not None:
            self.video.release()
            self.video = None
        if self.video_path is not None:
            if self.video_frames:
                self.get_logger().info(f'REC saved {self.video_frames} frames -> {self.video_path}')
            else:
                self.get_logger().warn(f'REC: no frames from {self.a.video_topic} '
                                       '(laptop.sh running? FASTDDS_BUILTIN_TRANSPORTS=UDPv4?)')
            self.video_path = None
        self.video_until = None

    def on_image(self, m: Image) -> None:
        if self.video_path is None:
            return
        if m.encoding not in ('bgr8', 'rgb8'):
            return
        img = np.frombuffer(m.data, np.uint8).reshape(m.height, m.step // 3, 3)[:, :m.width]
        if m.encoding == 'rgb8':
            img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        else:
            img = img.copy()
        if self.video is None:
            self.video = cv2.VideoWriter(str(self.video_path), cv2.VideoWriter_fourcc(*'mp4v'),
                                         self.a.video_fps, (m.width, m.height))
        st = self.status
        d = math.dist(self.goal, self.pose[:2]) if self.goal and self.pose else None
        lines = [f't {time.monotonic() - self.video_t0:5.1f}s  goal '
                 + (f'{d:.2f} m' if d is not None else 'done'),
                 f"state {st.get('state', '?')}  src {st.get('src', st.get('source', '?'))}  "
                 f"v {st.get('v', 0):.3f}  w {st.get('w', 0):+.2f}"]
        for i, text in enumerate(lines):
            y = 28 + 28 * i
            cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4)
            cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        self.video.write(img)
        self.video_frames += 1

    # ---- board crossing (stop-line frame) ----------------------------------
    @staticmethod
    def frame_to_odom(pt, anchor):
        x, y, th = anchor
        return (x + pt[0] * math.cos(th) - pt[1] * math.sin(th),
                y + pt[0] * math.sin(th) + pt[1] * math.cos(th))

    def on_stop_line(self, m: String) -> None:
        if self.road != 'BOARD' or self.pose is None or self.frozen:
            return
        try:
            doc = json.loads(m.data)
            x, y = float(doc['x']), float(doc['y'])
        except (ValueError, KeyError, TypeError):
            return
        px, py, th = self.pose
        ahead = (x - px) * math.cos(th) + (y - py) * math.sin(th)
        side = -(x - px) * math.sin(th) + (y - py) * math.cos(th)
        if not 0.20 <= ahead <= 0.70 or abs(side) > 0.05:
            return
        if not self.run:  # placing the robot: only the latest sightings count
            now = time.monotonic()
            while self.line_hits and now - self.line_hits[0][0] > 2.0:
                self.line_hits.popleft()
        if self.line_hits:
            mx = statistics.median(h[1] for h in self.line_hits)
            my = statistics.median(h[2] for h in self.line_hits)
            # Close to the line it leaves the camera's view and the crosswalk just past
            # it can be reported instead: keep the line already seen.
            near = (mx - px) * math.cos(th) + (my - py) * math.sin(th)
            if near < 0.30 or math.dist((x, y), (mx, my)) > 0.06:
                return
        self.line_hits.append((time.monotonic(), x, y, th))

    def board_anchor(self, max_age=None):
        """Stop-line frame: median of recent camera sightings, else the estimate."""
        hits = [h for h in self.line_hits if max_age is None or time.monotonic() - h[0] <= max_age]
        if hits:
            return (statistics.median(h[1] for h in hits), statistics.median(h[2] for h in hits),
                    math.atan2(statistics.median(math.sin(h[3]) for h in hits),
                               statistics.median(math.cos(h[3]) for h in hits))), True
        if self.pose is None:
            return None, False
        x, y, th = self.pose
        L = self.a.line_ahead
        return (x + L * math.cos(th), y + L * math.sin(th), th), False

    def board_goal(self, gx, gy) -> None:
        if self.run is not None:
            self.get_logger().error(f'{self.run} is still running; wait for it to end (or stop it). Goal ignored.')
            return
        anchor, seen = self.board_anchor(max_age=2.0)
        best = min(BOARD_TARGETS, key=lambda k: math.dist((gx, gy), self.frame_to_odom(BOARD_TARGETS[k], anchor)))
        tx, ty = self.frame_to_odom(BOARD_TARGETS[best], anchor)
        miss = math.dist((gx, gy), (tx, ty))
        if miss > self.a.pick_m:
            self.get_logger().error(f'Goal is {miss:.2f} m from the nearest point ({best}); click on the '
                                    'T2L or T2R circle. Ignored.')
            return
        if not seen:
            self.line_hits.clear()
        self.line_anchor, self.frozen = anchor, False
        self.run, self.run_active, self.still_since = best, False, None
        self.goal, self.best = (tx, ty), math.inf
        scenario = {'T2L': 'V2L', 'T2R': 'V2R'}[best]
        self.rec_start()
        self.send({'cmd': 'start', 'scenario': scenario})
        where = 'stop line seen by the camera' if seen else f'stop line assumed {self.a.line_ahead:.2f} m ahead'
        self.get_logger().info(f'GOAL {best}: start {scenario} (vision only; point laid from the {where})')

    def board_update(self) -> None:
        """While approaching, move the frame onto the stop line the camera sees."""
        if self.frozen or not self.line_hits:
            return
        anchor, seen = self.board_anchor()
        if not seen:
            return
        moved = math.dist(anchor[:2], self.line_anchor[:2])
        self.line_anchor = anchor
        self.goal = self.frame_to_odom(BOARD_TARGETS[self.run], anchor)
        if moved > 0.01:
            self.get_logger().info(f'stop line seen: point moved {moved * 100:.0f} cm',
                                   throttle_duration_sec=1.0)

    def board_freeze(self, why: str) -> None:
        self.board_update()
        self.frozen = True
        self.get_logger().info(f'{why}: stop-line frame fixed')

    def draw_board(self) -> None:
        anchor = self.line_anchor if self.run else self.board_anchor(max_age=2.0)[0]
        if anchor is None:
            return
        arr, stamp = MarkerArray(), self.get_clock().now().to_msg()
        to = lambda q: self.frame_to_odom(q, anchor)  # noqa: E731
        self._markers(arr, stamp, to,
                      solid=BOARD_SOLID, yellow=BOARD_YELLOW, stop=BOARD_STOP, box=BOARD_BOX,
                      dotted=BOARD_PATHS, targets=BOARD_TARGETS, start=None)
        self.markers.publish(arr)

    def _markers(self, arr, stamp, to, solid, stop, dotted, targets, start, yellow=(), box=None):
        from geometry_msgs.msg import Point

        def mk(mid, kind, scale, rgba):
            m = Marker()
            m.header.frame_id, m.header.stamp = 'odom', stamp
            m.ns, m.id, m.type, m.action = 'road', mid, kind, Marker.ADD
            m.pose.orientation.w = 1.0
            m.scale.x = m.scale.y = m.scale.z = scale
            m.color.r, m.color.g, m.color.b, m.color.a = rgba
            return m

        def pts(m, seq):
            for q in seq:
                x, y = to(q)
                m.points.append(Point(x=x, y=y, z=0.0))

        mid = 0
        for line in solid:
            m = mk(mid, Marker.LINE_STRIP, 0.02, (1.0, 1.0, 1.0, 0.9)); pts(m, line); arr.markers.append(m); mid += 1
        for line in yellow:
            m = mk(mid, Marker.LINE_STRIP, 0.02, (1.0, 0.85, 0.0, 0.9)); pts(m, line); arr.markers.append(m); mid += 1
        m = mk(mid, Marker.LINE_STRIP, 0.025, (1.0, 0.2, 0.2, 1.0)); pts(m, stop); arr.markers.append(m); mid += 1
        if box:
            m = mk(mid, Marker.LINE_STRIP, 0.006, (0.6, 0.6, 0.6, 0.6)); pts(m, box); arr.markers.append(m); mid += 1
        for path in dotted:
            m = mk(mid, Marker.LINE_LIST, 0.012, (0.4, 0.8, 1.0, 0.8))
            seg = [q for i in range(0, len(path) - 1, 2) for q in (path[i], path[i + 1])]
            pts(m, seg); arr.markers.append(m); mid += 1
        for name, q in targets.items():
            x, y = to(q)
            active = self.run == name
            c = mk(mid, Marker.CYLINDER, 0.10, (0.1, 1.0, 0.1, 0.8) if active else (1.0, 0.6, 0.0, 0.7))
            c.scale.z = 0.01; c.pose.position.x, c.pose.position.y = x, y
            arr.markers.append(c); mid += 1
            t = mk(mid, Marker.TEXT_VIEW_FACING, 0.08, (1.0, 1.0, 1.0, 1.0))
            t.text = name; t.pose.position.x, t.pose.position.y, t.pose.position.z = x, y, 0.1
            arr.markers.append(t); mid += 1
        if start is not None:
            x, y = to(start)
            t = mk(mid, Marker.TEXT_VIEW_FACING, 0.06, (1.0, 0.8, 0.2, 1.0))
            t.text = 'start'; t.pose.position.x, t.pose.position.y, t.pose.position.z = x, y, 0.1
            arr.markers.append(t); mid += 1
        # clear markers left from a longer drawing
        for k in range(mid, mid + 10):
            d = Marker(); d.header.frame_id = 'odom'; d.ns, d.id, d.action = 'road', k, Marker.DELETE
            arr.markers.append(d)

    # ---- T2 test road ----------------------------------------------------
    def t2_to_odom(self, pt, anchor):
        fwd, left = pt[1] - T2_START[1], T2_START[0] - pt[0]
        x, y, th = anchor
        return (x + fwd * math.cos(th) - left * math.sin(th),
                y + fwd * math.sin(th) + left * math.cos(th))

    def draw(self) -> None:
        if self.road == 'BOARD':
            return self.draw_board()
        anchor = self.anchor or self.pose
        if anchor is None:
            return
        arr, stamp = MarkerArray(), self.get_clock().now().to_msg()

        def mk(mid, kind, scale, rgba):
            m = Marker()
            m.header.frame_id, m.header.stamp = 'odom', stamp
            m.ns, m.id, m.type, m.action = 't2', mid, kind, Marker.ADD
            m.pose.orientation.w = 1.0
            m.scale.x = m.scale.y = m.scale.z = scale
            m.color.r, m.color.g, m.color.b, m.color.a = rgba
            return m

        def pts(m, seq):
            from geometry_msgs.msg import Point
            for q in seq:
                x, y = self.t2_to_odom(q, anchor)
                m.points.append(Point(x=x, y=y, z=0.0))

        mid = 0
        for line in T2_SOLID:
            m = mk(mid, Marker.LINE_STRIP, 0.02, (1.0, 1.0, 1.0, 0.9)); pts(m, line); arr.markers.append(m); mid += 1
        m = mk(mid, Marker.LINE_STRIP, 0.025, (1.0, 0.2, 0.2, 1.0)); pts(m, T2_STOP); arr.markers.append(m); mid += 1
        for arc in T2_DOTTED:
            m = mk(mid, Marker.LINE_LIST, 0.012, (0.8, 0.8, 0.8, 0.8))
            seg = [q for i in range(0, len(arc) - 1, 2) for q in (arc[i], arc[i + 1])]
            pts(m, seg); arr.markers.append(m); mid += 1
        for name, q in T2_TARGETS.items():
            x, y = self.t2_to_odom(q, anchor)
            active = self.run == name
            c = mk(mid, Marker.CYLINDER, 0.10, (0.1, 1.0, 0.1, 0.8) if active else (1.0, 0.6, 0.0, 0.7))
            c.scale.z = 0.01; c.pose.position.x, c.pose.position.y = x, y
            arr.markers.append(c); mid += 1
            t = mk(mid, Marker.TEXT_VIEW_FACING, 0.08, (1.0, 1.0, 1.0, 1.0))
            t.text = name; t.pose.position.x, t.pose.position.y, t.pose.position.z = x, y, 0.1
            arr.markers.append(t); mid += 1
        x, y = self.t2_to_odom(T2_START, anchor)
        t = mk(mid, Marker.TEXT_VIEW_FACING, 0.06, (1.0, 0.8, 0.2, 1.0))
        t.text = 'start'; t.pose.position.x, t.pose.position.y, t.pose.position.z = x, y, 0.1
        arr.markers.append(t)
        self.markers.publish(arr)

    def t2_goal(self, gx, gy) -> None:
        if self.run is not None:
            self.get_logger().error(f'{self.run} is still running; wait for it to end (or stop it). Goal ignored.')
            return
        anchor = self.pose
        best = min(T2_TARGETS, key=lambda k: math.dist((gx, gy), self.t2_to_odom(T2_TARGETS[k], anchor)))
        tx, ty = self.t2_to_odom(T2_TARGETS[best], anchor)
        miss = math.dist((gx, gy), (tx, ty))
        if miss > self.a.pick_m:
            self.get_logger().error(f'Goal is {miss:.2f} m from the nearest point ({best}); click on the '
                                    'T2L or T2R circle. Ignored.')
            return
        self.anchor, self.run, self.run_active, self.still_since = anchor, best, False, None
        self.goal, self.best = (tx, ty), math.inf
        scenario = {'T2L': 'V2L', 'T2R': 'V2R'}[best] if self.a.vision else best
        self.rec_start()
        self.send({'cmd': 'start', 'scenario': scenario})
        how = 'vision only' if self.a.vision else 'vision + T2 map'
        self.get_logger().info(f'GOAL {best}: start {scenario} ({how}: stop line, turn, stop on the {best} point)')

    def t2_end(self, why: str) -> None:
        self.get_logger().info(f'GOAL STOP {self.run} ({why}). Put the robot back on the T2 start for the next run.')
        self.goal, self.run, self.anchor = None, None, None
        self.line_anchor, self.frozen = None, False
        self.line_hits.clear()
        if self.video_path is not None:
            self.video_until = time.monotonic() + self.a.video_tail_s

    def on_odom(self, m: Odometry) -> None:
        p = m.pose.pose
        self.pose = (p.position.x, p.position.y, yaw_of(p.orientation))

    def on_goal(self, m: PoseStamped) -> None:
        if self.pose is None:
            self.get_logger().error('No /odom yet. Goal ignored.')
            return
        gx, gy = m.pose.position.x, m.pose.position.y
        frame = m.header.frame_id or 'odom'
        if frame != 'odom':
            try:
                t = self.tf.lookup_transform('odom', frame, rclpy.time.Time())
            except Exception as e:  # noqa: BLE001  (tf2 raises several types)
                self.get_logger().error(f'No TF {frame} -> odom ({e}); is localization running? Goal ignored.')
                return
            q, tr = t.transform.rotation, t.transform.translation
            yaw = yaw_of(q)
            gx, gy = (tr.x + math.cos(yaw) * gx - math.sin(yaw) * gy,
                      tr.y + math.sin(yaw) * gx + math.cos(yaw) * gy)
        if self.road == 'BOARD':
            self.board_goal(gx, gy)
            return
        if self.road:
            self.t2_goal(gx, gy)
            return
        x, y, th = self.pose
        ahead = (gx - x) * math.cos(th) + (gy - y) * math.sin(th)
        side = -(gx - x) * math.sin(th) + (gy - y) * math.cos(th)
        if ahead < 0.10:
            self.get_logger().error(f'Goal is not ahead of the robot ({ahead:+.2f} m). Ignored.')
            return
        scenario = self.a.scenario
        if scenario == 'auto':
            scenario = 'V2L' if side > self.a.side_m else 'V2R' if side < -self.a.side_m else 'LK5'
        how = {'V2L': 'keep lane, at a stop line turn LEFT', 'V2R': 'keep lane, at a stop line turn RIGHT',
               'LK5': 'keep lane'}.get(scenario, scenario)
        self.goal, self.best = (gx, gy), math.inf
        self.run_active, self.still_since = False, None
        self.rec_start()
        self.send({'cmd': 'start', 'scenario': scenario})
        self.get_logger().info(f'GOAL ({frame}) {ahead:.2f} m ahead, {side:+.2f} m to the side -> {scenario} '
                               f'({how}, stop on the goal)')

    def tick(self) -> None:
        if self.video_until is not None and time.monotonic() >= self.video_until:
            self.rec_stop()
        if self.goal is None or self.pose is None:
            return
        if self.road == 'BOARD':
            self.board_update()
            if not self.frozen and self.line_anchor is not None:
                lx, ly, lth = self.line_anchor
                past = (self.pose[0] - lx) * math.cos(lth) + (self.pose[1] - ly) * math.sin(lth)
                if past > 0.05:
                    self.board_freeze('past the stop line')
        if self.road:
            d = math.dist(self.goal, self.pose[:2])
            self.best = min(self.best, d)
            st = self.status.get('state')
            if self.a.vision:
                moving = abs(self.status.get('v', 0.0)) > 1e-3 or abs(self.status.get('w', 0.0)) > 1e-3
                now = time.monotonic()
                if moving:
                    self.run_active, self.still_since = True, None
                elif self.run_active:
                    self.still_since = self.still_since or now
                    if now - self.still_since > self.a.idle_end_s:  # the run ended by itself
                        self.t2_end(f'run ended by the brain ({st}), {d * 100:.0f} cm from the point')
                        return
                if self.road == 'BOARD' and not self.frozen:
                    self.best = math.inf  # judge the point only once the turn has begun
                    return
                if d <= self.a.stop_m or (self.best <= self.a.reach_m and d > self.best + 0.02):
                    self.send({'cmd': 'stop'})
                    why = 'reached' if d <= self.a.stop_m else f'closest {self.best * 100:.0f} cm, passing it'
                    self.t2_end(f'{why}; stop sent')
                return
            if self.status.get('mission') == self.run and st not in ('arrived', 'idle', None):
                self.run_active = True
            if self.run_active and st == 'arrived':
                self.t2_end(f'arrived, {d * 100:.0f} cm from the point')
            elif self.best <= self.a.reach_m and d > self.best + 0.10:  # backup: overshot
                self.send({'cmd': 'stop'})
                self.t2_end(f'overshot: closest {self.best * 100:.0f} cm, now {d * 100:.0f} cm -> stop sent')
            return
        d = math.dist(self.goal, self.pose[:2])
        self.best = min(self.best, d)
        moving = abs(self.status.get('v', 0.0)) > 1e-3 or abs(self.status.get('w', 0.0)) > 1e-3
        now = time.monotonic()
        waiting = self.status.get('state') == 'no_guide'  # in the junction, waiting for the guide dashes
        if moving or waiting:
            self.run_active, self.still_since = True, None
        elif self.run_active:
            self.still_since = self.still_since or now
            if now - self.still_since > self.a.idle_end_s:
                self.get_logger().info(f"GOAL END: the brain stopped by itself ({self.status.get('state')}), "
                                       f'{d * 100:.0f} cm from the goal; give a new goal to drive again')
                self.goal = None
                if self.video_path is not None:
                    self.video_until = time.monotonic() + self.a.video_tail_s
                return
        reached = d <= self.a.stop_m
        passed = self.best <= self.a.reach_m and d > self.best + 0.02  # closest point is behind us
        # Safety: driving away from the goal (it was missed by more than reach_m): stop anyway.
        away = self.best < 1.0 and d > self.best + self.a.away_m
        if away and not passed:
            self.send({'cmd': 'stop'})
            self.get_logger().warn(f'GOAL MISSED: closest {self.best * 100:.0f} cm, now moving away '
                                   f'({d * 100:.0f} cm) -> stop sent')
            self.goal = None
            if self.video_path is not None:
                self.video_until = time.monotonic() + self.a.video_tail_s
            return
        if reached or passed:
            self.send({'cmd': 'stop'})
            why = 'reached' if reached else f'closest {self.best * 100:.0f} cm, passing it'
            self.get_logger().info(f'GOAL STOP ({why}); give a new goal to drive again')
            self.goal = None
            if self.video_path is not None:
                self.video_until = time.monotonic() + self.a.video_tail_s


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--scenario', default='auto',
                    help='auto: V2L / V2R / LK5 by the goal direction; or a fixed scenario (e.g. LK5)')
    ap.add_argument('--away-m', type=float, default=0.12,
                    help='stop when the robot gets this much further from the goal than its closest so far')
    ap.add_argument('--side-m', type=float, default=0.20,
                    help='auto: goal this far left/right of the robot -> left/right turn run')
    ap.add_argument('--stop-m', type=float, default=0.05)
    ap.add_argument('--reach-m', type=float, default=0.30)
    ap.add_argument('--road', choices=['T2', 'BOARD'], default=None,
                    help='T2 = tape road of amode-testroads page 2; BOARD = the printed board T-junction, '
                         'north approach (vision only)')
    ap.add_argument('--line-ahead', type=float, default=0.47,
                    help='BOARD: stop line distance assumed before the camera reports it (m)')
    ap.add_argument('--vision', action='store_true',
                    help='T2: map-free V2L/V2R (vision lanes only) instead of T2L/T2R')
    ap.add_argument('--idle-end-s', type=float, default=3.0,
                    help='T2 vision: run counts as ended after the brain commands zero this long')
    ap.add_argument('--pick-m', type=float, default=0.35,
                    help='T2: goal must be this close to the T2L or T2R point')
    ap.add_argument('--no-record', dest='record', action='store_false', help='do not record video')
    ap.add_argument('--video-topic', default='/pinky_1/amode/guide_debug',
                    help='guide_debug: dashes and fitted turn circles (laptop_vision.sh); '
                         'or /pinky_1/amode/stop_line_debug')
    ap.add_argument('--video-dir', default='~/amode_runs')
    ap.add_argument('--video-fps', type=float, default=8.0)
    ap.add_argument('--video-tail-s', type=float, default=2.0)
    a = ap.parse_args()
    rclpy.init()
    node = GoalStop(a)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if rclpy.ok() and node.goal is not None:
            node.send({'cmd': 'stop'})
        try:
            node.rec_stop()
        except Exception:  # noqa: BLE001  (context may already be shut down by Ctrl+C)
            if node.video is not None:
                node.video.release()
                print(f'REC saved {node.video_frames} frames -> {node.video_path}')
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
