"""test/test_detour_path.py - detour_path.py 단위 테스트 (ROS 없음)

역할: 옆으로 비켰다가 돌아오는 회피 경로가 조건을 지켜 만들어지는지, 만들면 안 되는
      상황에서는 만들지 않는지(= 멈춤) 확인한다.
확인 항목: 장애물 크기 재기, 같은 방향 옆 차로 쪽으로 비키고 돌아오기, 벽·장애물 여유,
          반대 방향 차로로는 비키지 않기, 차로 끝·너무 가까운 장애물은 불가,
          회피 중 다시 만들기, 앞쪽 다시 막힘 판정, 실제 시험 맵에서 만들기
시험 환경: 길이 2 m 직선 2 차로 가짜 지도와, 레포의 실제 시험 맵
          (config/maps/test_map/map.pgm, config/lane_graph.geojson)
실행: python3 -m pytest -q test/test_detour_path.py
"""

# --- 표준 라이브러리 ---
import math  # 값 비교, 각도
import re  # PGM 머리말 읽기
from pathlib import Path  # 설정 폴더 경로

# --- 외부 라이브러리 ---
import numpy as np  # 점 배열

# --- 시험 대상 ---
from amode_driving.avoid_geometry import (
    WallMap,  # 지도 벽
    at,  # (s, 옆 거리) -> 지도 점
    body_to_points,  # 몸체와 장애물 사이 거리
    body_to_wall,  # 몸체와 벽 사이 거리
    corners,  # 몸체 꼭짓점
    lane_segments,  # 그래프의 차로 엣지
    opposing_near,  # 반대 방향 차로 검사
    to_frame,  # 지도 점 -> (s, 옆 거리)
)
from amode_driving.detour_path import (
    DetourConfig,  # 회피 기준값
    blocked_ahead,  # 앞쪽 다시 막힘 판정
    build_detour,  # 회피 경로 만들기
    measure,  # 장애물 크기 재기
)

# 기존 차로 그래프, 경로 점 채우기
from amode_driving.lane_graph import LaneGraph, densify

CFG = DetourConfig()  # 기본 기준값 그대로 시험
CONFIG = Path(__file__).resolve().parents[1] / 'config'  # 패키지의 config 폴더
# 내 차로: x 축을 따라 (0, 0) 에서 (2, 0) 까지 2 cm 간격
STRAIGHT = np.column_stack((np.arange(0.0, 2.001, 0.02), np.zeros(101)))
# 차로 2 개: y 0 (내 차로) 과 왼쪽 0.195 m 옆 차로
NODES = {0: (0.0, 0.0), 1: (2.0, 0.0), 2: (0.0, 0.195), 3: (2.0, 0.195)}
# 옆 차로 같은 방향
SAME_WAY = lane_segments(LaneGraph(NODES, [(0, 1, False), (2, 3, False)]))
# 옆 차로 반대 방향
ONCOMING = lane_segments(LaneGraph(NODES, [(0, 1, False), (3, 2, False)]))


# === 시험용 지도와 장애물 ===
def make_wall(right_y: float = -0.13) -> WallMap:
    """(-0.2, -0.5) 에서 시작하는 2.4 x 1 m 지도. 오른쪽 벽 right_y, 왼쪽 벽 y 0.31."""
    occupied = np.zeros((50, 120), dtype=bool)  # 칸 크기 2 cm
    occupied[int((right_y + 0.5) / 0.02)] = True  # 오른쪽 벽 한 줄
    occupied[40] = True  # 왼쪽 벽 한 줄 (옆 차로 너머)
    return WallMap(occupied, ~occupied, 0.02, (-0.2, -0.5))


def box(s: float, path: np.ndarray = STRAIGHT) -> np.ndarray:
    """경로의 s 지점 차로 가운데에 놓인 폭 8 cm 물체의 앞면 칸 (라이다에 보이는 모양)."""
    side = np.linspace(-0.04, 0.04, 9)  # 좌우 1 cm 간격
    front = at(path, np.full(9, s), side)
    return np.vstack((front, at(path, np.full(9, s + 0.01), side)))  # 두께 1 cm


def build(cells, lanes, wall, s_robot=0.30, l_robot=0.0):
    """장애물을 재고 회피 경로를 만든다 (로봇은 기본으로 s 0.30, 차로 가운데)."""
    obstacle = measure(cells, STRAIGHT, s_robot, CFG)
    return build_detour(STRAIGHT, s_robot, l_robot, obstacle, cells, wall, lanes, CFG)


# === 장애물 크기 재기 ===
def test_measure_extent_and_depth() -> None:
    """앞면 위치와 좌우 폭을 재고, 안 보이는 뒤쪽 길이는 폭만큼으로 둔다."""
    obstacle = measure(box(1.0), STRAIGHT, 0.30, CFG)
    assert math.isclose(obstacle.s0, 1.0)  # 앞면
    assert math.isclose(obstacle.lo, -0.04) and math.isclose(obstacle.hi, 0.04)
    assert math.isclose(obstacle.s1, 1.08)  # 앞면 + 폭 0.08


def test_measure_ignores_cells_behind_the_robot() -> None:
    """로봇이 이미 지나친 칸은 장애물로 재지 않는다."""
    assert measure(box(0.2), STRAIGHT, 0.30, CFG) is None


# === 회피 경로가 만들어지는 경우 ===
def test_detour_moves_to_the_same_way_lane_and_returns() -> None:
    """오른쪽이 벽이면 같은 방향인 왼쪽 옆 차로 쪽으로 비킨 뒤 원래 차로로 돌아온다."""
    detour = build(box(1.0), SAME_WAY, make_wall())
    assert detour is not None
    assert 0.14 <= detour.offset_m <= 0.205  # 왼쪽(+)으로, 지나갈 만큼만
    assert detour.clearance_m >= CFG.target_m  # 여유 3 cm 확보
    assert math.isclose(detour.s_return, 1.08 + CFG.pad_s_m + CFG.ramp_m)
    assert np.allclose(detour.poses[0], [0.35, 0.0])  # 로봇 앞 5 cm 에서 시작
    assert abs(detour.poses[-1][1]) < 0.005  # 원래 차로 위에서 끝남
    assert np.allclose(detour.path[-1], STRAIGHT[-1])  # 그 뒤는 원래 경로 끝까지


def test_every_detour_pose_keeps_the_clearances() -> None:
    """회피 경로의 모든 점에서 장애물 여유(1 cm + 바퀴 보정 3 cm)와 벽 여유(1 cm)를 지킨다."""
    cells, wall = box(1.0), make_wall()
    detour = build(cells, SAME_WAY, wall)
    gap = body_to_points(detour.poses, detour.yaws, cells, CFG.body_half_m).min()
    assert gap - CFG.obstacle_pad_m > CFG.margin_m  # 장애물
    wall_gap = body_to_wall(detour.poses, detour.yaws, wall, CFG.body_half_m)
    assert wall_gap > CFG.wall_margin_m  # 벽


# === 역주행 금지 ===
def test_no_detour_into_an_oncoming_lane() -> None:
    """왼쪽 옆 차로가 반대 방향이고 오른쪽이 벽이면 경로를 만들지 않는다 (= 멈춤)."""
    assert build(box(1.0), ONCOMING, make_wall()) is None


def test_detour_takes_the_side_away_from_the_oncoming_lane() -> None:
    """왼쪽이 반대 방향 차로여도 오른쪽에 빈 길이 있으면 오른쪽으로 비킨다."""
    detour = build(box(1.0), ONCOMING, make_wall(right_y=-0.45))  # 오른쪽 벽을 멀리
    assert detour is not None and detour.offset_m < 0  # 오른쪽(-)
    body = corners(detour.poses, detour.yaws, CFG.body_half_m).reshape(-1, 2)
    yaws = np.zeros(len(body))  # 내 차로 방향 = 동쪽
    assert not opposing_near(ONCOMING, body, yaws, CFG.opposing_reach_m).any()


# === 경로를 만들 수 없는 경우 (= 멈춤) ===
def test_no_detour_when_the_lane_ends_behind_the_obstacle() -> None:
    """장애물 뒤로 돌아올 차로가 남지 않으면 만들지 않는다 (경로 끝 10 cm 앞 장애물)."""
    assert build(box(1.90), SAME_WAY, make_wall(), s_robot=1.2) is None


def test_no_detour_when_the_obstacle_is_too_close() -> None:
    """장애물이 너무 가까워 옆으로 옮길 앞 거리가 모자라면 만들지 않는다."""
    assert build(box(0.48), SAME_WAY, make_wall()) is None  # 로봇 앞 18 cm


# === 회피 중 ===
def test_rebuild_starts_from_the_current_offset() -> None:
    """회피 중 다시 만들 때는 차로 가운데가 아니라 지금 옆 위치(0.10 m)에서 시작한다."""
    detour = build(box(1.0), SAME_WAY, make_wall(), s_robot=0.6, l_robot=0.10)
    assert detour is not None
    assert math.isclose(to_frame(detour.poses[:1], STRAIGHT)[1][0], 0.10)


def test_blocked_ahead_sees_only_new_cells_in_front() -> None:
    """이미 피한 장애물은 막힘이 아니고, 회피 경로 위에 새로 생긴 칸만 막힘으로 본다."""
    cells = box(1.0)
    detour = build(cells, SAME_WAY, make_wall())
    assert blocked_ahead(detour, 0.40, cells, CFG) is False  # 원래 장애물뿐
    # 회피 경로 위의 점
    on_detour = detour.poses[np.argmin(np.abs(detour.s - 1.0))][None]
    assert blocked_ahead(detour, 0.40, np.vstack((cells, on_detour)), CFG) is True
    # 지난 뒤
    assert blocked_ahead(detour, 1.20, np.vstack((cells, on_detour)), CFG) is False


# === 실제 시험 맵 ===
def test_detour_on_the_real_test_map() -> None:
    """레포의 시험 맵과 차로 그래프에서도 벽·장애물 여유를 지키는 회피 경로가 나온다."""
    raw = (CONFIG / 'maps/test_map/map.pgm').read_bytes()
    head = re.match(rb'P5\s+(?:#.*\s+)*(\d+)\s+(\d+)\s+\d+\s', raw)  # 폭, 높이
    shape = (int(head[2]), int(head[1]))
    # 그림은 위 행부터라 뒤집어 행 0 을 원점 y 쪽으로 맞춘다
    image = np.frombuffer(raw[head.end() :], dtype=np.uint8).reshape(shape)[::-1]
    wall = WallMap(image < 89, image > 205, 0.02, (-0.12, 0.40))  # map.yaml 의 값
    graph = LaneGraph.from_geojson(CONFIG / 'lane_graph.geojson', reverse=True)
    # lane_planner 와 같은 순서로 출발 -> 목적지 경로를 만든다 (snap, plan, densify)
    start = graph.snap((0.2, 2.27), 0.0, 0.30, math.radians(60))
    goal = graph.snap((1.019, 1.201), -1.67, 0.30, math.radians(60))
    path = np.array(densify(graph.plan((0.2, 2.27), start, goal), 0.02))
    cells = box(0.85, path)  # 경로 0.85 m 지점에 폭 8 cm 장애물
    obstacle = measure(cells, path, 0.25, CFG)  # 로봇은 0.25 m 지점
    detour = build_detour(
        path, 0.25, 0.0, obstacle, cells, wall, lane_segments(graph), CFG
    )
    assert detour is not None and abs(detour.offset_m) >= 0.14  # 옆으로 14 cm 넘게 비킴
    gap = body_to_points(detour.poses, detour.yaws, cells, CFG.body_half_m).min()
    assert gap - CFG.obstacle_pad_m > CFG.margin_m  # 장애물 여유
    assert body_to_wall(detour.poses, detour.yaws, wall, 0.055) > CFG.wall_margin_m
