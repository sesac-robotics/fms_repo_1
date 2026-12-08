"""test/test_avoid_geometry.py - avoid_geometry.py 단위 테스트 (ROS 없음)

역할: 회피에 쓰는 좌표·거리 계산이 손으로 계산한 값과 같은지 확인한다.
확인 항목: 경로 누적 거리, 경로 기준 좌표 변환과 그 반대 변환, 지도 벽 거리와 빈 칸,
          몸체 정사각형과 점·벽 사이 거리, 반대 방향 차로 판정
시험 환경: 길이 2 m 직선 경로와 2 x 1 m 가짜 지도 (실제 지도 파일을 쓰지 않음)
실행: python3 -m pytest -q test/test_avoid_geometry.py
"""

# --- 표준 라이브러리 ---
import math  # 값 비교, 각도

# --- 외부 라이브러리 ---
import numpy as np  # 점 배열

# --- 시험 대상 ---
from amode_driving.avoid_geometry import (
    WallMap,  # 지도 벽
    arc_lengths,  # 경로 누적 거리
    at,  # (s, 옆 거리) -> 지도 점
    body_to_points,  # 몸체와 점 사이 거리
    body_to_wall,  # 몸체와 벽 사이 거리
    lane_segments,  # 그래프의 차로 엣지
    opposing_near,  # 반대 방향 차로 검사
    to_frame,  # 지도 점 -> (s, 옆 거리)
)
from amode_driving.lane_graph import LaneGraph  # 기존 차로 그래프

# x 축을 따라 (0, 0) 에서 (2, 0) 까지 2 cm 간격으로 가는 직선 경로
STRAIGHT = np.column_stack((np.arange(0.0, 2.001, 0.02), np.zeros(101)))


# === 시험용 지도 ===
def make_wall() -> WallMap:
    """(0, -0.5) 에서 시작하는 2 x 1 m 지도. y -0.30 에 벽 한 줄, y 0.40 위는 모르는 칸."""
    occupied = np.zeros((50, 100), dtype=bool)  # 칸 크기 2 cm, 50 행 x 100 열
    occupied[10] = True  # 행 10 = y -0.30 ~ -0.28
    free = ~occupied
    free[45:] = False  # 행 45 부터 = y 0.40 위
    return WallMap(occupied, free, 0.02, (0.0, -0.5))


# === 경로 기준 좌표 ===
def test_arc_lengths_of_a_straight_path() -> None:
    """직선 2 m 경로의 누적 거리는 0 에서 시작해 2.0 으로 끝난다."""
    arc = arc_lengths(STRAIGHT)
    assert math.isclose(arc[0], 0.0)
    assert math.isclose(arc[-1], 2.0, abs_tol=1e-9)


def test_to_frame_gives_distance_along_and_left_offset() -> None:
    """경로 왼쪽 점은 옆 거리 +, 오른쪽 점은 - 로 나온다 (회피 방향의 부호 기준)."""
    s, left = to_frame(np.array([[0.51, 0.07], [1.23, -0.04]]), STRAIGHT)
    assert np.allclose(s, [0.51, 1.23])  # 따라 간 거리 = x
    assert np.allclose(left, [0.07, -0.04])  # 옆 거리 = y


def test_to_frame_follows_a_corner() -> None:
    """꺾인 경로에서는 가장 가까운 선분 기준으로 잰다 (모서리를 돈 뒤의 점)."""
    path = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]])  # 동쪽 1 m 뒤 북쪽 1 m
    s, left = to_frame(np.array([[0.9, 0.5]]), path)
    assert math.isclose(s[0], 1.5)  # 첫 선분 1.0 + 둘째 선분 0.5
    assert math.isclose(left[0], 0.1)  # 북쪽으로 갈 때 왼쪽 = 서쪽


def test_at_is_the_inverse_of_to_frame_on_a_curve() -> None:
    """굽은 길에서 at 으로 만든 점을 to_frame 에 넣으면 원래 (s, 옆 거리) 가 나온다."""
    angle = np.linspace(0.0, math.pi / 2, 80)
    curve = np.column_stack((np.sin(angle), 1.0 - np.cos(angle)))  # 반지름 1 m 좌회전
    s_in, left_in = np.array([0.3, 0.9, 1.2]), np.array([0.10, -0.08, 0.05])
    s, left = to_frame(at(curve, s_in, left_in), curve)
    assert np.allclose(s, s_in, atol=0.005)  # 5 mm 안에서 같음
    assert np.allclose(left, left_in, atol=0.005)


# === 지도 벽 ===
def test_wall_map_distance_and_outside() -> None:
    """벽 칸 안은 0, 벽에서 5 칸 떨어진 점은 0.10 m, 지도 밖은 -1 이다."""
    wall = make_wall()
    dist = wall.wall_dist(np.array([[1.0, -0.29], [1.0, -0.19], [5.0, 0.0]]))
    assert math.isclose(dist[0], 0.0)  # 벽 칸 안
    assert math.isclose(dist[1], 0.10)  # 행 15, 벽 행 10 에서 5 칸
    assert dist[2] == -1.0  # 지도 밖 (회피 경로 검사에서 불가로 처리됨)


def test_wall_map_free_cells() -> None:
    """빈 칸만 True. 모르는 칸과 벽 칸의 점은 장애물로 쓰지 않기 위한 검사."""
    free = make_wall().is_free(np.array([[1.0, 0.0], [1.0, 0.45], [1.0, -0.29]]))
    assert free.tolist() == [True, False, False]  # 빈 칸, 모르는 칸, 벽 칸


# === 몸체 정사각형과의 거리 ===
def test_body_to_points_square_distance() -> None:
    """몸체 앞 점은 앞면에서 잰 거리, 몸체 안 점은 음수, 먼 점은 inf 이다."""
    poses, yaws = np.array([[0.0, 0.0]]), np.array([0.0])  # 원점에서 +x 를 봄
    ahead = body_to_points(poses, yaws, np.array([[0.10, 0.0]]), 0.055)
    inside = body_to_points(poses, yaws, np.array([[0.02, 0.0]]), 0.055)
    far = body_to_points(poses, yaws, np.array([[0.50, 0.0]]), 0.055)
    assert math.isclose(ahead[0], 0.045)  # 0.10 - 반폭 0.055
    assert math.isclose(inside[0], -0.035)  # 0.02 - 0.055, 몸체 안
    assert math.isinf(far[0])  # 0.2 m 밖은 계산하지 않음


def test_body_to_points_uses_the_rotated_corner() -> None:
    """몸체가 45 도 돌면 꼭짓점이 앞으로 나온다 (원이 아니라 사각형으로 검사하는 이유)."""
    poses, point = np.array([[0.0, 0.0]]), np.array([[0.10, 0.0]])
    turned = body_to_points(poses, np.array([math.pi / 4]), point, 0.055)
    assert math.isclose(turned[0], 0.10 - 0.055 * math.sqrt(2), abs_tol=1e-9)


def test_body_to_wall_measures_from_the_body_edge() -> None:
    """벽 거리는 몸체 중심이 아니라 몸체 둘레에서 잰다. 둘레가 벽 칸에 들면 0 이다."""
    wall = make_wall()
    gap = body_to_wall(np.array([[1.0, -0.20]]), np.array([0.0]), wall, 0.055)
    assert math.isclose(gap, 0.04)  # 오른쪽 변 y -0.255 는 벽 행에서 2 칸 위
    assert body_to_wall(np.array([[1.0, -0.25]]), np.array([0.0]), wall, 0.055) == 0


# === 반대 방향 차로 ===
def test_opposing_near_only_flags_oncoming_lanes() -> None:
    """반대 방향 차로가 가까울 때만 True. 같은 방향 차로나 먼 차로는 False 이다."""
    nodes = {0: (0.0, 0.0), 1: (2.0, 0.0), 2: (2.0, 0.19), 3: (0.0, 0.19)}
    graph = LaneGraph(nodes, [(0, 1, False), (2, 3, False)])  # y 0 동쪽, y 0.19 서쪽
    points = np.array([[1.0, 0.12], [1.0, 0.05], [1.0, 0.12]])
    yaws = np.array([0.0, 0.0, math.pi])  # 동쪽, 동쪽, 서쪽으로 가는 중
    flags = opposing_near(lane_segments(graph), points, yaws, 0.10)
    # 1) 동쪽으로 가며 서쪽 차로에 7 cm  2) 14 cm 로 멀다  3) 서쪽으로 가며 서쪽 차로 옆
    assert flags.tolist() == [True, False, False]
