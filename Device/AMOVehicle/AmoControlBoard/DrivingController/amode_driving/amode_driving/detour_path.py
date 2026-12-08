"""amode_driving/detour_path.py - 장애물을 옆으로 비켰다가 돌아오는 경로 (ROS 없음)

역할: 차로를 막은 장애물을 옆으로 비켜 지나간 뒤 원래 차로로 돌아오는 경로를 만든다.
입력: 지금 주행 경로 점열, 로봇 위치(경로를 따라 간 거리 s, 옆 거리), 장애물 칸 Cx2,
      지도 벽 WallMap, 차로 엣지(lane_segments), 설정 DetourConfig
출력: Detour (보낼 경로, 옆으로 비킨 거리, 여유, 원래 차로로 돌아온 지점). 못 만들면 None
방법: 로봇 앞 5 cm 에서 시작해 장애물 4 cm 앞까지 옆으로 부드럽게(3t^2 - 2t^3) 옮기고,
      장애물 4 cm 뒤까지 유지한 다음 25 cm 에 걸쳐 원래 차로로 돌아온다.
      옆 거리 후보(-0.25~+0.25 m, 5 mm 간격)를 지금 위치에서 가까운 순으로 보며,
      아래를 모두 지키는 첫 후보를 쓴다 (여유 3 cm 를 못 채우면 여유가 가장 큰 후보).
      - 몸체(0.11 x 0.11 m)가 지도 벽에서 1 cm 넘게 떨어짐
      - 몸체가 장애물에서 1 cm + 바퀴 보정 3 cm 넘게 떨어짐
      - 몸체 꼭짓점 10 cm 안에 반대 방향 차로가 없음 (역주행 금지)
      지킬 후보가 하나도 없으면 None 을 돌려주고, 부른 쪽이 로봇을 멈춘다.
쓰는 곳: avoid_state.py, 2단계의 lane_avoid 노드. 로봇을 움직이지 않는다.
확인: python3 -m pytest -q test/test_detour_path.py
"""

# --- 표준 라이브러리 ---
from dataclasses import dataclass  # 설정·결과 묶음

# --- 외부 라이브러리 ---
import numpy as np  # 점 배열 계산

# --- 이 패키지 ---
from amode_driving.avoid_geometry import (
    BODY_HALF_M,  # 몸체 반폭 0.055 m
    Segments,  # 차로 엣지 자료형
    WallMap,  # 지도 벽
    arc_lengths,  # 경로 누적 거리
    at,  # (s, 옆 거리) -> 지도 점
    body_to_points,  # 몸체와 장애물 사이 거리
    body_to_wall,  # 몸체와 벽 사이 거리
    corners,  # 몸체 꼭짓점
    opposing_near,  # 반대 방향 차로 검사
    to_frame,  # 지도 점 -> (s, 옆 거리)
)
from amode_driving.lane_graph import headings  # 점열의 진행 방향 (기존 파일)


# === 설정과 자료형 ===
@dataclass(frozen=True)
class DetourConfig:
    """회피 경로의 모양과 여유 (m)."""

    lead_m: float = 0.05  # 회피 시작점: 로봇 앞 이 거리
    pad_s_m: float = 0.04  # 장애물 앞뒤로 옆 거리를 유지하는 길이
    ramp_m: float = 0.25  # 원래 차로로 돌아오는 길이
    slope: float = 0.8  # 옆/앞 비율 한도 (이보다 급하게 꺾지 않음)
    step_m: float = 0.02  # 경로 점 간격
    offset_step_m: float = 0.005  # 옆 거리 후보 간격
    offset_max_m: float = 0.25  # 옆 거리 후보 범위 (차로 가운데 기준 좌우)
    wall_margin_m: float = 0.01  # 몸체와 지도 벽 사이 여유
    margin_m: float = 0.01  # 몸체와 장애물 사이 여유 (바퀴 보정을 뺀 뒤)
    obstacle_pad_m: float = 0.03  # 바퀴 보정: 라이다 면보다 낮아 안 보이는 부분
    target_m: float = 0.03  # 여유가 이만큼 남으면 더 찾지 않음
    opposing_reach_m: float = 0.10  # 몸체 꼭짓점이 반대 방향 차로에서 떨어질 거리
    near_m: float = 0.15  # 이 값의 절반보다 가까운 칸은 지나친 것으로 봄
    body_half_m: float = BODY_HALF_M


@dataclass(frozen=True)
class Obstacle:
    """경로 기준 장애물 범위 (m)."""

    s0: float  # 앞면
    s1: float  # 뒷면 (추정)
    lo: float  # 오른쪽 끝 (경로 왼쪽이 +)
    hi: float  # 왼쪽 끝


@dataclass(frozen=True)
class Detour:
    """회피 경로와 그 정보."""

    path: np.ndarray  # 컨트롤러에 보낼 경로 = 회피 구간 + 원래 경로의 나머지
    poses: np.ndarray  # 회피 구간의 점
    yaws: np.ndarray  # 회피 구간 점마다 진행 방향
    s: np.ndarray  # 회피 구간 점마다 원래 경로를 따라 간 거리
    offset_m: float  # 옆으로 비킨 거리 (왼쪽 +)
    clearance_m: float  # 벽·장애물과의 가장 작은 여유
    s_return: float  # 원래 차로로 돌아온 지점


# === 장애물 크기 재기 ===
def measure(
    cells: np.ndarray, path: np.ndarray, s_robot: float, cfg: DetourConfig
) -> Obstacle | None:
    """장애물 덩어리의 범위를 잰다. 로봇 앞에 칸이 없으면 None."""
    if not len(cells):
        return None
    s, left = to_frame(cells, path)
    ahead = s > s_robot + cfg.near_m / 2  # 이미 지나친 칸은 뺌
    if not ahead.any():
        return None
    s, left = s[ahead], left[ahead]
    lo, hi = float(left.min()), float(left.max())
    s0 = float(s.min())
    # 라이다에는 앞면만 보이므로 앞뒤 길이는 옆 폭 이상으로 둔다
    return Obstacle(s0, max(float(s.max()), s0 + hi - lo), lo, hi)


# === 회피 경로 만들기 ===
def build_detour(
    path: np.ndarray,  # 지금 주행 경로 (원래 차로)
    s_robot: float,  # 로봇이 경로를 따라 간 거리
    l_robot: float,  # 로봇이 경로에서 옆으로 벗어난 거리 (다시 만들 때 0 이 아님)
    obstacle: Obstacle,
    cells: np.ndarray,  # 쌓인 장애물 칸 전부
    wall: WallMap,
    lanes: Segments,
    cfg: DetourConfig,
) -> Detour | None:
    """모든 검사를 지키는 회피 경로 가운데 지금 옆 위치에서 가장 가까운 것. 없으면 None."""
    end = float(arc_lengths(path)[-1])
    s_start = s_robot + cfg.lead_m  # 회피 시작
    s_hold, s_past = obstacle.s0 - cfg.pad_s_m, obstacle.s1 + cfg.pad_s_m  # 유지 구간
    s_return = min(s_past + cfg.ramp_m, end)  # 원래 차로로 돌아온 지점
    # 옆으로 비키는 데 쓸 길이, 원래 차로로 돌아오는 데 쓸 길이
    out_len, back_len = s_hold - s_start, s_return - s_past
    if back_len < 2 * cfg.step_m:
        return None  # 장애물 뒤로 돌아올 차로가 모자람
    s = np.arange(s_start, s_return - cfg.step_m / 2, cfg.step_m)
    up = np.clip((s - s_start) / max(out_len, cfg.step_m), 0, 1)  # 비키는 구간 0 -> 1
    down = np.clip((s_return - s) / back_len, 0, 1)  # 돌아오는 구간 1 -> 0
    up, down = 3 * up**2 - 2 * up**3, 3 * down**2 - 2 * down**3  # 부드러운 곡선
    # 몸체 꼭짓점 4개마다 그 지점의 차로 방향 (반대 방향 차로 검사에 씀)
    lane_yaw = np.repeat(np.array(headings(at(path, s, 0.0))), 4)
    cs, cl = to_frame(cells, path) if len(cells) else (np.zeros(0), np.zeros(0))
    span = (cs > s_start - 0.1) & (cs < s_return + 0.1)
    # 걸린 덩어리만이 아니라 회피 구간 둘레의 장애물 칸 전부와 여유를 검사한다
    nearby = cells[span & (np.abs(cl) < cfg.offset_max_m + 0.1)]
    steps = round(cfg.offset_max_m / cfg.offset_step_m)
    offsets = np.arange(-steps, steps + 1) * cfg.offset_step_m  # 옆 거리 후보
    best: Detour | None = None
    for d in sorted(offsets, key=lambda v: abs(v - l_robot)):  # 지금 위치에서 가까운 순
        if abs(d - l_robot) > cfg.slope * max(out_len, 0.0) + 0.005:
            continue  # 비킬 앞 거리가 모자람
        if abs(d) > cfg.slope * back_len + 0.005:
            continue  # 돌아올 거리가 모자람
        offset = np.where(s < s_hold, l_robot + (d - l_robot) * up, d * down)
        poses = at(path, s, offset)
        yaws = np.array(headings(poses))
        gap_wall = body_to_wall(poses, yaws, wall, cfg.body_half_m)  # 벽 여유
        gap = body_to_points(poses, yaws, nearby, cfg.body_half_m).min()
        gap = float(gap) - cfg.obstacle_pad_m  # 장애물 여유 (바퀴 보정을 뺌)
        if gap_wall <= cfg.wall_margin_m or gap <= cfg.margin_m:
            continue  # 벽이나 장애물에 너무 가까움
        body = corners(poses, yaws, cfg.body_half_m).reshape(-1, 2)
        if opposing_near(lanes, body, lane_yaw, cfg.opposing_reach_m).any():
            continue  # 반대 방향 차로로는 절대 들어가지 않음
        clearance = min(gap_wall, gap)
        if best is None or clearance > best.clearance_m:
            rest = path[arc_lengths(path) >= s_return]  # 돌아온 뒤의 원래 경로
            full = np.vstack((poses, rest))
            best = Detour(full, poses, yaws, s, float(d), clearance, s_return)
        if clearance >= cfg.target_m:
            break  # 여유가 충분하면 덜 비키는 이 후보로 정함
    return best


# === 회피 중: 앞쪽 회피 경로가 다시 막혔는지 ===
def blocked_ahead(
    detour: Detour, s_robot: float, cells: np.ndarray, cfg: DetourConfig
) -> bool:
    """로봇 앞에 남은 회피 경로에서 몸체가 장애물에 닿을 만큼 가까우면 True."""
    ahead = detour.s > s_robot  # 아직 안 지난 점만
    gaps = body_to_points(
        detour.poses[ahead], detour.yaws[ahead], cells, cfg.body_half_m
    )
    return bool(len(gaps)) and float(gaps.min()) - cfg.obstacle_pad_m <= cfg.margin_m
