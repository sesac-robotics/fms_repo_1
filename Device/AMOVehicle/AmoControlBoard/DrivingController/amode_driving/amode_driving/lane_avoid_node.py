"""amode_driving/lane_avoid_node.py - 장애물 회피 (ROS 2 노드, 이름 lane_avoid)

역할: 주행 차로를 막은 장애물을 라이다로 찾아, 옆으로 비켰다가 원래 차로로 돌아오는 경로로
      주행을 잠시 넘겨받는다. 경로를 만들 수 없으면 멈춘다. 판단은 avoid_core.py 가 한다.
- 구독 : /scan (LaserScan, best-effort)         장애물 점
         /map (OccupancyGrid, transient local)  지도 벽
         /lane_path (Path)                       lane_planner 의 주행 경로 (원래 차로)
         /lane_goal (PoseStamped)                목적지 (기억해 두고, 오면 감시부터 다시)
         follow_path/_action/status              지금 주행 중인지
         TF map -> 라이다 (스캔 시각), map -> base_footprint (로봇 위치)
- 발행 : /lane_avoid/path (Path, RViz 확인용 회피 경로), /lane_goal (회피 뒤 돌려주기)
- 액션 : follow_path (회피 경로 보내기), follow_path/_action/cancel_goal (멈추기)
방법: 회피 경로를 follow_path 에 보내면 Nav2 가 lane_planner 의 주행을 끝내고 이 경로를 따른다.
      그래프 파일과 방향은 실행 중인 lane_planner 의 파라미터에서 읽는다 (먼저 떠 있어야 함).
      dry_run 이 true(기본)면 판단·로그·/lane_avoid/path 발행만 하고 명령은 보내지 않는다.
실행: python3 -m amode_driving.lane_avoid_node --ros-args --params-file <obstacle_avoid.yaml>
      (시뮬은 -p use_sim_time:=true, 실제로 움직이려면 -p dry_run:=false 를 붙임)
"""

# --- 표준 라이브러리 ---
from collections import deque  # 스캔 대기열
from pathlib import Path  # 그래프 파일 경로

# --- ROS 2 ---
import rclpy  # ROS 2 파이썬
from action_msgs.msg import GoalStatus, GoalStatusArray  # 액션 진행 상태
from action_msgs.srv import CancelGoal  # 주행 취소
from geometry_msgs.msg import PoseStamped  # 목적지
from nav2_msgs.action import FollowPath  # 경로 따라가기 액션
from nav_msgs.msg import OccupancyGrid  # 지도
from nav_msgs.msg import Path as PathMsg  # 경로
from rcl_interfaces.srv import GetParameters  # lane_planner 파라미터 읽기
from rclpy import qos  # 구독 QoS
from rclpy.action import ActionClient  # 액션 보내기
from rclpy.node import Node  # 노드 기본 클래스
from rclpy.time import Time  # TF 조회 시각
from sensor_msgs.msg import LaserScan  # 라이다 스캔
from tf2_ros import Buffer, TransformListener  # TF

# --- 이 패키지 ---
from amode_driving import avoid_ros as conv  # 메시지 변환
from amode_driving.avoid_core import AvoidCore, Step  # 판단부
from amode_driving.avoid_geometry import lane_segments  # 그래프의 차로 엣지
from amode_driving.avoid_state import Action, StateConfig  # 할 일 이름, 기준값
from amode_driving.detour_path import DetourConfig  # 회피 기준값
from amode_driving.lane_graph import LaneGraph  # 기존: 차로 그래프
from amode_driving.lane_planner_node import yaw_of  # 기존: 쿼터니언 -> 방향각
from amode_driving.obstacle_points import PointsConfig  # 감지 기준값

ACTIVE = (GoalStatus.STATUS_ACCEPTED, GoalStatus.STATUS_EXECUTING)  # 주행 중인 상태


class LaneAvoid(Node):
    def __init__(self) -> None:
        super().__init__('lane_avoid')
        self.dry_run = self.declare_parameter('dry_run', True).value  # 기본: 안 보냄
        self.scan_wait = self.declare_parameter('scan_wait_s', 2.0).value
        self.core: AvoidCore | None = None  # 그래프를 읽은 뒤 만들어짐
        self.goal: PoseStamped | None = None  # 기억해 둔 목적지
        self.driving, self.goal_handle = False, None  # 주행 중인지 / 내가 보낸 주행
        self.wall, self.asked = None, False  # 먼저 온 지도 / lane_planner 에 물어봤는지
        self.scans: deque = deque(maxlen=30)  # 아직 처리 안 한 스캔
        self.tf = Buffer()
        TransformListener(self.tf, self)
        latched = qos.DurabilityPolicy.TRANSIENT_LOCAL  # 늦게 떠도 지도를 받음
        map_qos = qos.QoSProfile(depth=1, durability=latched)
        status_qos = qos.qos_profile_action_status_default
        sub = self.create_subscription
        sub(LaserScan, '/scan', self.on_scan, qos.qos_profile_sensor_data)
        sub(OccupancyGrid, '/map', self.on_map, map_qos)
        sub(PathMsg, '/lane_path', self.on_path, 10)
        sub(PoseStamped, '/lane_goal', self.on_goal, 10)
        sub(GoalStatusArray, 'follow_path/_action/status', self.on_status, status_qos)
        self.path_pub = self.create_publisher(PathMsg, '/lane_avoid/path', 10)
        self.goal_pub = self.create_publisher(PoseStamped, '/lane_goal', 10)
        self.client = ActionClient(self, FollowPath, 'follow_path')
        self.cancel = self.create_client(CancelGoal, 'follow_path/_action/cancel_goal')
        self.planner = self.create_client(GetParameters, '/lane_planner/get_parameters')
        self.create_timer(self.declare_parameter('period_s', 0.1).value, self.on_timer)

    # === 시작: lane_planner 와 같은 그래프 읽기 ===
    def ask_planner(self) -> None:
        if not self.planner.service_is_ready():
            return self.get_logger().info('Waiting for lane_planner', once=True)
        self.asked = True
        request = GetParameters.Request(names=['graph', 'reverse_graph'])
        self.planner.call_async(request).add_done_callback(self.on_planner)

    def on_planner(self, future) -> None:
        file, reverse = (v for v in future.result().values)  # graph, reverse_graph 값
        graph = LaneGraph.from_geojson(Path(file.string_value), reverse.bool_value)
        cfgs = [
            conv.load_config(self, c) for c in (PointsConfig, DetourConfig, StateConfig)
        ]
        self.core = AvoidCore(lane_segments(graph), *cfgs)
        if self.wall is not None:
            self.core.set_map(self.wall)
        note = f'{len(graph.lane_edges)} lane edges, reverse={reverse.bool_value}'
        self.get_logger().info(f'lane_avoid ready: {note}, dry_run={self.dry_run}')

    # === 구독 ===
    def on_scan(self, msg: LaserScan) -> None:
        self.scans.append(msg)  # 처리는 타이머에서 (스캔 시각의 TF 가 필요)

    def on_map(self, msg: OccupancyGrid) -> None:
        self.wall = conv.grid_to_wall(msg)
        if self.core is not None:
            self.core.set_map(self.wall)

    def on_path(self, msg: PathMsg) -> None:
        if self.core is not None:  # lane_planner 가 새로 만든 원래 차로 경로
            self.core.set_path(conv.path_points(msg))
            self.get_logger().info(f'Lane path received: {len(msg.poses)} points')

    def on_goal(self, msg: PoseStamped) -> None:
        self.goal = msg  # 돌려줄 때 다시 낼 목적지
        if self.core is not None:
            self.core.new_goal()  # 감시부터 다시

    def on_status(self, msg: GoalStatusArray) -> None:
        self.driving = any(s.status in ACTIVE for s in msg.status_list)  # 주행 중인지

    # === 주기 처리 ===
    def pose_at(self, frame: str, stamp: Time) -> tuple[float, float, float] | None:
        """지도 기준 frame 의 (x, y, 방향각). 그 시각의 TF 가 없으면 None."""
        try:
            t = self.tf.lookup_transform('map', frame, stamp).transform
        except Exception:  # noqa: BLE001 - TF 가 아직 없으면 None
            return None
        return t.translation.x, t.translation.y, yaw_of(t.rotation)

    def feed_scans(self) -> None:
        """쌓인 스캔을 찍힌 시각의 라이다 위치로 지도 좌표에 옮겨 판단부에 넣는다."""
        waiting, newest = [], Time.from_msg(self.scans[-1].header.stamp)
        while self.scans:
            m = self.scans.popleft()
            stamp = Time.from_msg(m.header.stamp)
            lidar = self.pose_at(m.header.frame_id, stamp)
            if lidar is not None:
                self.core.add_scan(conv.scan_to_map(m, lidar))
            elif (newest - stamp).nanoseconds * 1e-9 < self.scan_wait:
                waiting.append(m)  # TF 가 늦으면 scan_wait_s 까지 기다렸다 다시 해 봄
        self.scans.extend(waiting)

    def on_timer(self) -> None:
        if self.core is None:
            return None if self.asked else self.ask_planner()  # 그래프부터 읽음
        if self.scans:
            self.feed_scans()
        robot = self.pose_at('base_footprint', Time())  # 가장 최근 로봇 위치
        waiting = self.core.missing(robot is not None)  # 아직 못 받은 입력
        if waiting:  # 조용히 기다리지 않고 5 초마다 알림
            return self.get_logger().info(waiting, throttle_duration_sec=5.0)
        now = self.get_clock().now().nanoseconds * 1e-9
        self.act(self.core.tick(now, robot[:2], self.driving or self.dry_run))

    # === 할 일 실행 ===
    def act(self, step: Step) -> None:
        if step.action is Action.NONE:
            return
        tag = ' (dry_run: nothing sent)' if self.dry_run else ''
        self.get_logger().info(f'{step.action.value}: {step.note}{tag}')
        if step.action is Action.SEND:
            path = conv.to_path(step.path, self.get_clock().now().to_msg())
            self.path_pub.publish(path)  # RViz 확인용은 dry_run 에서도 발행
            if not self.dry_run:
                goal = FollowPath.Goal(path=path)
                goal.controller_id = 'FollowPath'  # lane_planner 와 같은 값
                goal.goal_checker_id = 'general_goal_checker'
                self.client.send_goal_async(goal).add_done_callback(self.on_accept)
        elif self.dry_run:
            return
        elif step.action is Action.CANCEL:
            self.cancel.call_async(CancelGoal.Request())  # 빈 요청 = 주행 전부 취소
        elif step.action is Action.HANDBACK and self.goal is not None:
            self.goal_pub.publish(self.goal)  # lane_planner 가 지금 위치에서 다시 계획

    def on_accept(self, future) -> None:
        handle = future.result()
        if not handle.accepted:
            return self.get_logger().error('FollowPath rejected')
        self.goal_handle = handle
        handle.get_result_async().add_done_callback(lambda f: self.on_result(f, handle))

    def on_result(self, future, handle) -> None:
        if handle is not self.goal_handle:
            return  # 내가 새 회피 경로로 바꿔 보낸 경우
        if future.result().status == GoalStatus.STATUS_SUCCEEDED:
            self.core.new_goal()  # 회피 경로로 목적지까지 도착
        else:
            self.act(self.core.lost())  # 회피 중 밀려났으면 다시 보냄


def main() -> None:
    rclpy.init()
    rclpy.spin(LaneAvoid())


if __name__ == '__main__':
    main()
