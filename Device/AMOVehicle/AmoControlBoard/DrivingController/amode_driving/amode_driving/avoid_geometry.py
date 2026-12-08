"""amode_driving/avoid_geometry.py - 장애물 회피용 기하 계산 (ROS 없음)

역할: 회피 경로를 만들고 검사할 때 쓰는 좌표·거리 계산을 모아 둔다.
- 경로 기준 좌표 : 지도 점 <-> (경로를 따라 간 거리 s, 경로 왼쪽으로 벗어난 거리)
- 지도 벽        : 점에서 가장 가까운 벽 칸까지 거리, 빈 칸 여부 (WallMap)
- 몸체 여유      : 몸체 정사각형(0.11 x 0.11 m)과 장애물 점·지도 벽 사이 거리
- 반대 차로      : 몸체 꼭짓점 가까이에 반대 방향 차로가 있는지 (역주행 금지 검사)
입력: numpy 배열 (점 Nx2, 지도 좌표 m), 각도는 rad. 차로는 기존 lane_graph.LaneGraph.
출력: numpy 배열 또는 실수. 토픽을 듣거나 보내지 않으며 로봇을 움직이지 않는다.
쓰는 곳: obstacle_points.py, detour_path.py
확인: python3 -m pytest -q test/test_avoid_geometry.py
"""

# --- 표준 라이브러리 ---
import math  # 몸체 방향의 cos, sin

# --- 외부 라이브러리 ---
import numpy as np  # 점 배열 계산
from scipy.ndimage import distance_transform_edt  # 칸마다 가장 가까운 벽까지 거리
from scipy.spatial import cKDTree  # 자세 가까이의 점 찾기

# --- 이 패키지 (기존 파일, 읽기만 함) ---
from amode_driving.lane_graph import (
    LaneGraph,  # 차로 그래프
    headings,  # 점열의 진행 방향
)

BODY_HALF_M = 0.055  # 몸체 반폭. RPP footprint 와 같은 값 (runtime_params.sh:11)
Segments = tuple[np.ndarray, np.ndarray]  # 차로 엣지의 (시작점들, 끝점들), 각각 Ex2


# === 경로 기준 좌표 ===
def arc_lengths(path: np.ndarray) -> np.ndarray:
    """경로 점마다 출발점부터 따라 간 거리(m)."""
    return np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]


def to_frame(points: np.ndarray, path: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """점마다 (경로를 따라 간 거리 s, 경로 왼쪽으로 벗어난 거리). 오른쪽은 음수."""
    a = path[:-1]  # 선분 시작점
    d = path[1:] - a  # 선분 방향
    length = np.maximum(np.linalg.norm(d, axis=1), 1e-9)
    v = points[:, None, :] - a[None]  # 점 x 선분
    t = np.clip((v * d).sum(axis=2) / length**2, 0.0, 1.0)  # 선분 위 투영 위치 0~1
    gap = v - t[..., None] * d  # 투영점에서 점까지
    i = np.argmin((gap**2).sum(axis=2), axis=1)  # 점마다 가장 가까운 선분
    rows = np.arange(len(points))
    along = arc_lengths(path)[i] + t[rows, i] * length[i]
    left = (d[i, 0] * v[rows, i, 1] - d[i, 1] * v[rows, i, 0]) / length[i]  # 외적
    return along, left


def at(path: np.ndarray, s: np.ndarray, offset: np.ndarray | float) -> np.ndarray:
    """경로의 s 지점에서 왼쪽으로 offset 만큼 옮긴 지도 점 (to_frame 의 반대)."""
    arc = arc_lengths(path)
    yaw = np.interp(s, arc, np.unwrap(headings(path)))  # s 지점의 경로 방향
    x = np.interp(s, arc, path[:, 0]) - offset * np.sin(yaw)
    y = np.interp(s, arc, path[:, 1]) + offset * np.cos(yaw)
    return np.column_stack((x, y))


# === 지도 벽 ===
class WallMap:
    """점유 격자 조회. 행 0 이 원점 y 쪽이다 (nav_msgs/OccupancyGrid 와 같은 순서)."""

    def __init__(
        self,
        occupied: np.ndarray,  # 벽 칸이면 True
        free: np.ndarray,  # 빈 칸이면 True (모르는 칸·벽 칸은 False)
        resolution: float,  # 칸 크기(m)
        origin: tuple[float, float],  # 행 0, 열 0 칸의 왼쪽 아래 모서리 좌표
    ) -> None:
        self.dist = distance_transform_edt(~occupied) * resolution  # 벽까지 거리표(m)
        self.free = free
        self.resolution = resolution
        self.origin = origin

    def _lookup(self, grid: np.ndarray, points: np.ndarray, outside: float):
        """점이 든 칸의 값을 읽는다. 지도 밖 점은 outside 값."""
        col = np.floor((points[:, 0] - self.origin[0]) / self.resolution).astype(int)
        row = np.floor((points[:, 1] - self.origin[1]) / self.resolution).astype(int)
        ok = (row >= 0) & (row < grid.shape[0]) & (col >= 0) & (col < grid.shape[1])
        out = np.full(len(points), outside)
        out[ok] = grid[row[ok], col[ok]]
        return out

    def wall_dist(self, points: np.ndarray) -> np.ndarray:
        """점마다 가장 가까운 벽 칸까지 거리(m). 지도 밖은 -1."""
        return self._lookup(self.dist, points, -1.0)

    def is_free(self, points: np.ndarray) -> np.ndarray:
        """점마다 지도의 빈 칸 안이면 True."""
        return self._lookup(self.free, points, 0.0) > 0


# === 몸체 정사각형과의 거리 ===
def _to_body(poses: np.ndarray, yaws: np.ndarray, local: np.ndarray) -> np.ndarray:
    """몸체 기준 점 Kx2 를 자세마다 지도 좌표로 옮긴다. 결과 NxKx2."""
    c, s = np.cos(yaws)[:, None], np.sin(yaws)[:, None]
    x = poses[:, :1] + local[:, 0] * c - local[:, 1] * s
    y = poses[:, 1:] + local[:, 0] * s + local[:, 1] * c
    return np.stack((x, y), axis=2)


def corners(poses: np.ndarray, yaws: np.ndarray, half: float) -> np.ndarray:
    """자세마다 몸체 꼭짓점 4개. 결과 Nx4x2."""
    square = np.array([[1, 1], [1, -1], [-1, -1], [-1, 1]]) * half
    return _to_body(poses, yaws, square)


def body_to_points(
    poses: np.ndarray, yaws: np.ndarray, points: np.ndarray, half: float
) -> np.ndarray:
    """자세마다 몸체 정사각형에서 가장 가까운 점까지 거리(m).

    점이 정사각형 안이면 음수, 0.2 m 안에 점이 없으면 inf.
    """
    out = np.full(len(poses), np.inf)
    if not len(points) or not len(poses):
        return out
    tree = cKDTree(points)
    for i, near in enumerate(tree.query_ball_point(poses, 0.2)):  # 0.2 m 안의 점만
        if not near:
            continue
        v = points[near] - poses[i]
        c, s = math.cos(yaws[i]), math.sin(yaws[i])
        qx = np.abs(v[:, 0] * c + v[:, 1] * s) - half  # 몸체 앞뒤 방향으로 벗어난 양
        qy = np.abs(-v[:, 0] * s + v[:, 1] * c) - half  # 몸체 좌우 방향으로 벗어난 양
        outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))  # 밖에 있을 때 거리
        out[i] = np.min(outside + np.minimum(np.maximum(qx, qy), 0))  # 안이면 음수
    return out


def body_to_wall(
    poses: np.ndarray, yaws: np.ndarray, wall: WallMap, half: float
) -> float:
    """모든 자세의 몸체 둘레(1 cm 간격) 가운데 벽에 가장 가까운 거리(m)."""
    edge = np.linspace(-half, half, max(2, round(2 * half / 0.01) + 1))
    side = np.full(len(edge), half)
    outline = np.r_[  # 왼쪽·오른쪽·앞·뒤 변
        np.c_[edge, side], np.c_[edge, -side], np.c_[side, edge], np.c_[-side, edge]
    ]
    placed = _to_body(poses, yaws, outline).reshape(-1, 2)
    return float(np.min(wall.wall_dist(placed)))


# === 반대 방향 차로 (역주행 금지) ===
def lane_segments(graph: LaneGraph) -> Segments:
    """그래프의 모든 차로 엣지(차선 변경 엣지 제외)의 시작점과 끝점."""
    start = np.array([graph.nodes[a] for a, _ in graph.lane_edges])
    end = np.array([graph.nodes[b] for _, b in graph.lane_edges])
    return start, end


def opposing_near(
    segments: Segments, points: np.ndarray, yaws: np.ndarray, reach: float
) -> np.ndarray:
    """점마다, 진행 방향 yaw 와 반대로 가는 차로가 reach 안에 있으면 True."""
    a, b = segments
    lo, hi = points.min(axis=0) - reach, points.max(axis=0) + reach
    box = np.all((np.maximum(a, b) >= lo) & (np.minimum(a, b) <= hi), axis=1)
    a, d = a[box], (b - a)[box]  # 점들 둘레에 있는 엣지만 계산
    if not len(a):
        return np.zeros(len(points), dtype=bool)
    v = points[:, None, :] - a[None]
    t = np.clip((v * d).sum(axis=2) / (d**2).sum(axis=1), 0.0, 1.0)
    close = np.linalg.norm(v - t[..., None] * d, axis=2) < reach  # 엣지까지 거리
    against = np.cos(yaws)[:, None] * d[:, 0] + np.sin(yaws)[:, None] * d[:, 1] < 0
    return np.any(close & against, axis=1)  # 가깝고 방향이 90도 넘게 다름
