"""amode_driving/avoid_ros.py - lane_avoid 노드의 메시지 변환 (ROS 메시지 <-> 계산용 값)

역할: lane_avoid_node.py 가 받은 메시지를 계산 모듈이 쓰는 값으로 바꾸고, 반대로도 바꾼다.
- load_config  : 기준값 묶음(PointsConfig 등)의 항목을 같은 이름의 노드 파라미터로 읽음
- grid_to_wall : /map (OccupancyGrid) -> WallMap (벽 칸, 빈 칸)
- path_points  : /lane_path (Path) -> 점 배열 Nx2
- scan_to_map  : /scan (LaserScan) + 그 시각의 라이다 위치 -> 지도 좌표 점 Nx2
- to_path      : 점 배열 Nx2 -> Path (점마다 진행 방향을 넣음)
쓰는 곳: lane_avoid_node.py. 토픽을 듣거나 보내지 않는다.
"""

# --- 표준 라이브러리 ---
import math  # 방향각 -> 쿼터니언
from dataclasses import fields  # 기준값 항목 목록

# --- 외부 라이브러리, ROS 2 ---
import numpy as np  # 점 배열
from geometry_msgs.msg import PoseStamped  # 경로 점
from nav_msgs.msg import Path as PathMsg  # 경로

# --- 이 패키지 ---
from amode_driving.avoid_geometry import WallMap  # 지도 벽
from amode_driving.lane_graph import headings  # 기존: 점열의 진행 방향
from amode_driving.scan_matcher import scan_points, transform  # 기존: 스캔 변환


def load_config(node, cls):
    """기준값 묶음 cls 의 항목을 같은 이름의 파라미터로 읽는다 (없으면 코드 기본값)."""
    values = {}
    for item in fields(cls):
        if not node.has_parameter(
            item.name
        ):  # 두 묶음에 같은 이름이 있으면 한 번만 선언
            node.declare_parameter(item.name, item.default)
        values[item.name] = node.get_parameter(item.name).value
    return cls(**values)


def grid_to_wall(msg) -> WallMap:
    """지도 메시지를 WallMap 으로. 값 100 = 벽, 0 = 빈 칸, -1 = 모르는 칸."""
    info = msg.info
    grid = np.array(msg.data, dtype=np.int8).reshape(info.height, info.width)
    origin = (info.origin.position.x, info.origin.position.y)
    return WallMap(grid > 50, grid == 0, info.resolution, origin)


def path_points(msg) -> np.ndarray:
    """경로 메시지의 점을 Nx2 배열로."""
    points = [[p.pose.position.x, p.pose.position.y] for p in msg.poses]
    return np.array(points, dtype=float).reshape(-1, 2)


def scan_to_map(msg, lidar: tuple[float, float, float]) -> np.ndarray:
    """스캔을 지도 좌표 점으로. lidar 는 스캔 시각의 라이다 (x, y, 방향각)."""
    ranges = np.asarray(msg.ranges, dtype=float)
    local = scan_points(
        ranges, msg.angle_min, msg.angle_increment, msg.range_min, msg.range_max
    )
    return transform(local, lidar)


def to_path(points: np.ndarray, stamp) -> PathMsg:
    """점 배열을 지도 기준 경로 메시지로. 방향은 다음 점을 향하게 한다."""
    path = PathMsg()
    path.header.frame_id = 'map'
    path.header.stamp = stamp
    for (x, y), yaw in zip(points.tolist(), headings(points), strict=True):
        pose = PoseStamped()
        pose.header = path.header
        pose.pose.position.x, pose.pose.position.y = x, y
        pose.pose.orientation.z = math.sin(yaw / 2)
        pose.pose.orientation.w = math.cos(yaw / 2)
        path.poses.append(pose)
    return path
