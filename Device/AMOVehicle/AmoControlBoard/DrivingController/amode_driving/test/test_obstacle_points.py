"""test/test_obstacle_points.py - obstacle_points.py 단위 테스트 (ROS 없음)

역할: 라이다 점에서 새 장애물을 고르고 확정하는 각 단계가 기준값대로 동작하는지 확인한다.
확인 항목: 지도에 없던 점만 남기기, 칸마다 스캔 수 세기, 앞쪽 통로 판정,
          연속 스캔 확정, 장애물 덩어리 묶기
시험 환경: 길이 2 m 직선 경로와 2 x 1 m 가짜 지도. 스캔 변환은 기존 scan_matcher 를 씀
실행: python3 -m pytest -q test/test_obstacle_points.py
"""

# --- 외부 라이브러리 ---
import numpy as np  # 점 배열

# --- 시험 대상 ---
from amode_driving.avoid_geometry import WallMap  # 지도 벽
from amode_driving.obstacle_points import (
    CellCounter,  # 칸마다 스캔 수 세기
    Confirm,  # 연속 스캔 확정
    PointsConfig,  # 감지 기준값
    ahead_mask,  # 앞쪽 통로 판정
    blob,  # 덩어리 묶기
    keep_new,  # 지도에 없던 점만 남기기
)
from amode_driving.scan_matcher import scan_points, transform  # 기존 스캔 변환

CFG = PointsConfig()  # 기본 기준값 그대로 시험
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


# === 1) 지도에 없던 점만 남기기 ===
def test_keep_new_drops_walls_and_unknown_cells() -> None:
    """길 가운데 점만 남는다. 벽 옆, 모르는 칸, 지도 밖 점은 장애물이 아니다."""
    # 길 가운데 / 벽에서 2 cm / 모르는 칸 / 지도 밖
    points = np.array([[1.0, 0.0], [1.0, -0.27], [1.0, 0.45], [9.0, 0.0]])
    kept = keep_new(points, make_wall(), CFG)
    assert kept.tolist() == [[1.0, 0.0]]


def test_keep_new_on_a_scan_converted_by_scan_matcher() -> None:
    """기존 scan_matcher 로 옮긴 스캔 점이 그대로 이어서 쓰이는지 확인한다."""
    ranges = np.array([np.inf, 0.5, np.inf])  # 정면 0.5 m 에만 반사
    local = scan_points(ranges, -0.1, 0.1, 0.05, 8.0)  # 라이다 기준 점
    # 로봇 (0.5, 0)
    kept = keep_new(transform(local, (0.5, 0.0, 0.0)), make_wall(), CFG)
    assert np.allclose(kept, [[1.0, 0.0]])  # 지도 좌표 (1.0, 0)


# === 2) 칸마다 찍힌 스캔 수 세기 ===
def test_cell_counter_counts_each_scan_once() -> None:
    """한 스캔의 점 여러 개가 같은 칸에 들어도 1 번으로 세고, 3 번째 스캔에서 칸이 쓰인다."""
    counter = CellCounter(CFG.vox_m)
    same_cell = np.array([[1.001, 0.001], [1.004, 0.006]])  # 둘 다 같은 1 cm 칸
    counter.add(same_cell)
    counter.add(same_cell)
    assert len(counter.cells(CFG.min_hits)) == 0  # 스캔 2 번으로는 모자람
    counter.add(same_cell)
    assert np.allclose(counter.cells(CFG.min_hits), [[1.005, 0.005]])  # 칸 가운데 좌표


def test_cell_counter_clear() -> None:
    """clear 뒤에는 쌓인 칸이 없다 (새 목적지를 받을 때 지우는 용도)."""
    counter = CellCounter(CFG.vox_m)
    for _ in range(3):
        counter.add(np.array([[1.0, 0.0]]))
    counter.clear()
    assert len(counter.cells(1)) == 0


# === 3) 내 경로 앞 통로 안의 점 ===
def test_ahead_mask_window() -> None:
    """로봇(s 0.30) 앞 0.15~1.0 m, 좌우 0.115 m 안의 점만 True 이다."""
    points = np.array(
        [
            [0.80, 0.02],  # 통로 안 -> True
            [0.40, 0.00],  # 0.15 m 보다 가까움
            [1.40, 0.00],  # 1.0 m 보다 멂
            [0.80, 0.19],  # 옆 차로 (내 통로 밖)
            [0.10, 0.00],  # 로봇 뒤
        ]
    )
    mask = ahead_mask(points, STRAIGHT, 0.30, CFG)
    assert mask.tolist() == [True, False, False, False, False]


# === 4) 연속 스캔으로 확정 ===
def test_confirm_needs_consecutive_scans() -> None:
    """점 3 개 넘는 스캔이 2 번 연달아 나와야 확정된다. 중간에 끊기면 다시 센다."""
    confirm = Confirm(CFG)
    assert confirm.update(5) is False  # 1 번째
    assert confirm.update(1) is False  # 점이 모자라 다시 셈
    assert confirm.update(4) is False  # 다시 1 번째
    assert confirm.update(3) is True  # 2 번 연속 -> 확정


# === 5) 장애물 덩어리 ===
def test_blob_returns_only_the_seeded_group() -> None:
    """걸린 점이 든 덩어리만 나온다. 한 칸 틈은 잇고, 30 cm 떨어진 덩어리는 뺀다."""
    near = np.array([[1.005, y] for y in (-0.015, -0.005, 0.015)])  # 가운데 한 칸 틈
    other = np.array([[1.305, 0.005], [1.315, 0.005]])  # 멀리 있는 다른 물체
    found = blob(np.vstack((near, other)), np.array([[1.003, -0.012]]), CFG.vox_m)
    assert sorted(found.tolist()) == sorted(near.tolist())


def test_blob_without_seed_is_empty() -> None:
    """걸린 점이 없으면 덩어리도 없다."""
    cells = np.array([[1.005, 0.005]])
    assert len(blob(cells, np.zeros((0, 2)), CFG.vox_m)) == 0
