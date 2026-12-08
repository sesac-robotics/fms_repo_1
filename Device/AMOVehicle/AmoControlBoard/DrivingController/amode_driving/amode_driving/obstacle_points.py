"""amode_driving/obstacle_points.py - 라이다 점에서 새 장애물 찾기 (ROS 없음)

역할: 지도 좌표로 옮긴 라이다 점 가운데 지도에 없던 물체만 골라, 내 주행 경로 앞을
      막는 장애물인지 판정한다.
입력: 지도 좌표 점 Nx2 (스캔 변환은 기존 scan_matcher.scan_points, transform 을 씀),
      지도 벽 WallMap, 지금 주행 경로 점열, 로봇이 경로를 따라 간 거리 s
출력: 장애물 칸 좌표 Cx2, 앞쪽 통로 안 점 표시, 장애물 확정 여부(True/False)
방법: 1) keep_new    : 지도 벽에서 5 cm 넘게 떨어지고 지도의 빈 칸에 있는 점만 남김
      2) CellCounter : 1 cm 칸에 쌓고 스캔 3번 넘게 찍힌 칸만 씀 (한 번 튄 점 제거)
      3) ahead_mask  : 로봇 앞 0.15~1.0 m, 경로 좌우 0.115 m 안의 점만 표시
      4) Confirm     : 그런 점이 3개 넘는 스캔이 2번 연달아 나오면 장애물로 확정
      5) blob        : 걸린 점과 이어진 칸 덩어리만 골라 장애물 하나로 묶음
쓰는 곳: 2단계의 lane_avoid 노드. 토픽을 듣거나 보내지 않으며 로봇을 움직이지 않는다.
확인: python3 -m pytest -q test/test_obstacle_points.py
"""

# --- 표준 라이브러리 ---
from dataclasses import dataclass  # 설정 묶음

# --- 외부 라이브러리 ---
import numpy as np  # 점 배열 계산
from scipy.ndimage import binary_dilation, label  # 칸 덩어리 묶기

# --- 이 패키지 ---
from amode_driving.avoid_geometry import WallMap, to_frame  # 지도 벽, 경로 기준 좌표


# === 설정 ===
@dataclass(frozen=True)
class PointsConfig:
    """감지 기준값 (거리 m, 횟수)."""

    wall_gap_m: float = 0.05  # 지도 벽에서 이 안의 점은 벽으로 보고 버림
    vox_m: float = 0.01  # 점을 쌓는 칸 크기
    min_hits: int = 3  # 칸을 쓰는 데 필요한 스캔 수
    near_m: float = 0.15  # 앞쪽 보는 범위 시작 (로봇 중심 기준)
    look_m: float = 1.0  # 앞쪽 보는 범위 끝
    corridor_half_m: float = (
        0.115  # 통로 반폭 = 몸체 0.055 + 바퀴 보정 0.03 + 여유 0.03
    )
    min_points: int = 3  # 스캔 하나에서 통로 안에 있어야 하는 점 수
    confirm_scans: int = 2  # 확정에 필요한 연속 스캔 수


# === 1) 지도에 없던 점만 남기기 ===
def keep_new(points: np.ndarray, wall: WallMap, cfg: PointsConfig) -> np.ndarray:
    """지도 벽에서 떨어져 있고 지도의 빈 칸에 있는 점만 돌려준다."""
    if not len(points):
        return points
    return points[(wall.wall_dist(points) > cfg.wall_gap_m) & wall.is_free(points)]


# === 2) 칸마다 찍힌 스캔 수 세기 ===
class CellCounter:
    """칸마다 몇 번의 스캔이 찍었는지 센다. 스캔 하나는 칸마다 한 번만 센다."""

    def __init__(self, vox_m: float) -> None:
        self.vox_m = vox_m
        self.hits: dict[tuple[int, int], int] = {}  # 칸 번호 -> 찍힌 스캔 수

    def add(self, points: np.ndarray) -> None:
        """스캔 하나의 점을 쌓는다."""
        for cell in set(map(tuple, np.floor(points / self.vox_m).astype(int).tolist())):
            self.hits[cell] = self.hits.get(cell, 0) + 1

    def cells(self, min_hits: int) -> np.ndarray:
        """min_hits 번 넘게 찍힌 칸의 가운데 좌표 Cx2."""
        kept = [cell for cell, n in self.hits.items() if n >= min_hits]
        if not kept:
            return np.zeros((0, 2))
        return (np.array(kept, dtype=float) + 0.5) * self.vox_m

    def clear(self) -> None:
        """쌓은 칸을 모두 지운다."""
        self.hits.clear()


# === 3) 내 경로 앞 통로 안의 점 ===
def ahead_mask(
    points: np.ndarray, path: np.ndarray, s_robot: float, cfg: PointsConfig
) -> np.ndarray:
    """점마다, 로봇 앞 통로 안이면 True."""
    if not len(points):
        return np.zeros(0, dtype=bool)
    s, left = to_frame(points, path)  # 경로 기준 앞 거리, 옆 거리
    ahead = (s > s_robot + cfg.near_m) & (s < s_robot + cfg.look_m)
    return ahead & (np.abs(left) < cfg.corridor_half_m)


# === 4) 연속 스캔으로 확정 ===
class Confirm:
    """통로 안 점이 충분한 스캔이 연달아 나오면 장애물로 확정한다."""

    def __init__(self, cfg: PointsConfig) -> None:
        self.cfg = cfg
        self.count = 0  # 지금까지 연달아 나온 스캔 수

    def update(self, points_in_window: int) -> bool:
        """스캔 하나의 통로 안 점 수를 넣는다. 확정되면 True."""
        enough = points_in_window >= self.cfg.min_points
        self.count = self.count + 1 if enough else 0  # 한 번이라도 모자라면 다시 셈
        return self.count >= self.cfg.confirm_scans


# === 5) 장애물 덩어리 ===
def blob(cells: np.ndarray, seeds: np.ndarray, vox_m: float) -> np.ndarray:
    """seeds 점이 든 덩어리의 칸만 돌려준다. 한 칸 틈까지는 이어진 것으로 본다."""
    if not len(cells) or not len(seeds):
        return np.zeros((0, 2))
    index = np.floor(cells / vox_m).astype(int)  # 칸 번호
    low = index.min(axis=0) - 2
    grid = np.zeros(tuple(index.max(axis=0) - low + 3), dtype=bool)
    grid[tuple((index - low).T)] = True  # 칸을 작은 그림에 찍음
    labels = label(binary_dilation(grid, np.ones((3, 3), dtype=bool)))[0]  # 덩어리 번호
    seed = np.floor(seeds / vox_m).astype(int) - low
    seed = seed[np.all((seed >= 0) & (seed < grid.shape), axis=1)]
    wanted = set(labels[tuple(seed.T)].tolist()) - {0}  # seeds 가 든 덩어리 번호
    return cells[np.isin(labels[tuple((index - low).T)], list(wanted))]
