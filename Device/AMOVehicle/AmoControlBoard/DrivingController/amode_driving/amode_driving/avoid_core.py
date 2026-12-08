"""amode_driving/avoid_core.py - 장애물 회피 판단부 (ROS 없음)

역할: 1단계 모듈 4개를 순서대로 불러, 주기마다 "지금 할 일" 하나를 정한다.
입력: set_map(지도 벽), set_path(lane_planner 의 주행 경로), new_goal(새 목적지 알림),
      add_scan(지도 좌표로 옮긴 스캔 점), tick(지금 시각, 로봇 위치, 주행 중 여부)
출력: Step(action, path, note)
      - NONE     : 할 일 없음
      - SEND     : path 를 컨트롤러에 보냄 (회피 구간 + 원래 경로의 나머지)
      - CANCEL   : 주행을 취소해 멈춤 (회피 경로를 만들 수 없음)
      - HANDBACK : 원래 차로로 돌아왔으니 주행을 lane_planner 에 돌려줌
방법: tick 한 번에 1) 로봇 위치를 경로 기준 좌표로 2) 돌아온 지점을 지났는지 3) 새 스캔이면
      앞쪽 통로 판정과 확정 4) 회피 중이면 앞쪽 회피 경로가 다시 막혔는지 5) 만들어야 하면
      덩어리 묶기 -> 크기 재기 -> 회피 경로 만들기 -> 결과에 따라 SEND 또는 CANCEL
쓰는 곳: lane_avoid_node.py (ROS 입출력). 이 파일은 토픽을 듣거나 보내지 않는다.
확인: python3 -m pytest -q test/test_avoid_core.py
"""

# --- 표준 라이브러리 ---
from dataclasses import dataclass  # 결과 묶음

# --- 외부 라이브러리 ---
import numpy as np  # 점 배열 계산

# --- 이 패키지 (1단계 모듈) ---
from amode_driving.avoid_geometry import Segments, WallMap, to_frame  # 차로, 지도, 좌표
from amode_driving.avoid_state import Action, AvoidState, Mode, StateConfig  # 상태 판단
from amode_driving.detour_path import (
    DetourConfig,  # 회피 기준값
    blocked_ahead,  # 앞쪽 다시 막힘 판정
    build_detour,  # 회피 경로 만들기
    measure,  # 장애물 크기 재기
)
from amode_driving.obstacle_points import (
    CellCounter,  # 칸마다 스캔 수 세기
    Confirm,  # 연속 스캔 확정
    PointsConfig,  # 감지 기준값
    ahead_mask,  # 앞쪽 통로 판정
    blob,  # 덩어리 묶기
    keep_new,  # 지도에 없던 점만 남기기
)

MAX_RESENDS = 3  # 회피 중 내 주행이 밀려났을 때 같은 경로를 다시 보내는 횟수


@dataclass(frozen=True)
class Step:
    """tick 의 결과: 할 일, 보낼 경로(SEND 일 때만), 로그에 쓸 설명."""

    action: Action = Action.NONE
    path: np.ndarray | None = None
    note: str = ''


class AvoidCore:
    """스캔 점과 로봇 위치를 받아 회피 판단을 한다."""

    def __init__(
        self,
        lanes: Segments,  # 그래프의 차로 엣지 (반대 방향 차로 검사용)
        points_cfg: PointsConfig,
        detour_cfg: DetourConfig,
        state_cfg: StateConfig,
    ) -> None:
        self.lanes, self.pcfg, self.dcfg = lanes, points_cfg, detour_cfg
        self.counter = CellCounter(points_cfg.vox_m)  # 쌓인 장애물 칸
        self.confirm = Confirm(points_cfg)  # 연속 스캔 수
        self.state = AvoidState(state_cfg)  # 감시 / 회피 중 / 멈춤
        self.wall: WallMap | None = None  # 지도 (아직 못 받았으면 None)
        self.path: np.ndarray | None = None  # 원래 차로 경로 (못 받았으면 None)
        self.latest = np.zeros((0, 2))  # 가장 최근 스캔의 새 점
        self.fresh = False  # 지난 tick 뒤에 새 스캔이 왔는지
        self.resends = 0  # 같은 회피 경로를 다시 보낸 횟수
        self.scans = 0  # 지금까지 받은 스캔 수

    # === 입력 ===
    def set_map(self, wall: WallMap) -> None:
        """지도를 받는다."""
        self.wall = wall

    def set_path(self, path: np.ndarray) -> None:
        """lane_planner 가 만든 주행 경로(원래 차로)를 받는다."""
        self.path = path if len(path) >= 2 else None

    def new_goal(self) -> None:
        """새 목적지가 왔다. 감시 상태로 돌아가고 쌓인 칸을 지운다."""
        self.state.reset()
        self.counter.clear()
        self.confirm.count, self.resends = 0, 0

    def add_scan(self, points: np.ndarray) -> None:
        """지도 좌표로 옮긴 스캔 하나의 점을 받는다."""
        if self.wall is None:
            return
        self.latest = keep_new(points, self.wall, self.pcfg)  # 지도에 없던 점만
        self.counter.add(self.latest)
        self.fresh, self.scans = True, self.scans + 1

    def missing(self, has_pose: bool) -> str:
        """아직 못 받은 입력을 알리는 글 (로그용). 다 받았으면 빈 글."""
        have = {
            'map (/map)': self.wall is not None,
            'lane path (/lane_path)': self.path is not None,
            'robot pose (TF map->base_footprint)': has_pose,
            'scan (/scan with TF map->lidar)': self.scans > 0,
        }
        names = ', '.join(name for name, ok in have.items() if not ok)
        return f'Waiting for: {names}' if names else ''

    # === 주기 판단 ===
    def tick(self, now: float, pose: tuple[float, float], driving: bool) -> Step:
        """지금 할 일을 정한다. now 는 초, pose 는 로봇의 지도 좌표 (x, y)."""
        if self.wall is None or self.path is None or not driving:
            return Step()  # 지도·경로가 없거나 주행 중이 아니면 아무것도 안 함
        if self.state.mode is Mode.STOPPED:
            return Step()  # 멈춘 뒤에는 새 목적지를 기다림
        s, left = to_frame(np.array([pose]), self.path)  # 경로 기준 로봇 위치
        s_robot, l_robot = float(s[0]), float(left[0])
        if self.state.on_progress(s_robot) is Action.HANDBACK:
            self.counter.clear()  # 지나온 장애물 칸은 지움
            self.confirm.count, self.resends = 0, 0
            return Step(
                Action.HANDBACK, note=f'passed, back on lane at s {s_robot:.2f}'
            )
        confirmed = False
        mask = ahead_mask(self.latest, self.path, s_robot, self.pcfg)  # 앞쪽 통로 안 점
        if self.fresh:  # 같은 스캔을 두 번 세지 않음
            confirmed = self.confirm.update(int(mask.sum()))
            self.fresh = False
        cells = self.counter.cells(self.pcfg.min_hits)  # 3 번 넘게 찍힌 칸
        detour = self.state.detour
        blocked = detour is not None and blocked_ahead(
            detour, s_robot, cells, self.dcfg
        )
        if not self.state.wants_build(now, confirmed, blocked):
            return Step()
        seeds = self.latest[mask]  # 감시 중: 통로 안에 걸린 점
        if detour is not None:  # 회피 중: 남은 회피 경로 가까이의 칸
            left_poses = detour.poses[detour.s > s_robot]  # 아직 안 지난 회피 점
            reach = 1.5 * self.dcfg.body_half_m + self.dcfg.obstacle_pad_m
            gap = np.linalg.norm(cells[:, None] - left_poses[None], axis=2)
            seeds = cells[gap.min(axis=1, initial=np.inf) <= reach]
        group = blob(cells, seeds, self.pcfg.vox_m)  # 걸린 점과 이어진 덩어리
        obstacle = measure(group, self.path, s_robot, self.dcfg)
        # 처음 만들 때는 3 칸은 보여야 크기를 믿는다 (회피 중 다시 만들 때는 바로)
        few = detour is None and len(group) < self.pcfg.min_points
        if obstacle is None or few:
            return Step()  # 칸이 아직 덜 쌓임: 다음 스캔을 기다림
        new = build_detour(
            self.path,
            s_robot,
            l_robot,
            obstacle,
            cells,
            self.wall,
            self.lanes,
            self.dcfg,
        )
        where = (
            f'obstacle {obstacle.s0 - s_robot:.2f} m ahead, '
            f'side {obstacle.lo:+.3f}..{obstacle.hi:+.3f} m'
        )
        if self.state.on_build(now, new) is Action.CANCEL:
            return Step(Action.CANCEL, note=f'{where}: no detour, stopping')
        note = (
            f'{where}: detour {new.offset_m:+.3f} m, clearance {new.clearance_m:.3f} m'
        )
        return Step(Action.SEND, new.path, note)

    # === 회피 중 내 주행이 끝났다는 결과가 왔을 때 ===
    def lost(self) -> Step:
        """회피 중 밀려났으면 같은 경로를 다시 보낸다. 3 번을 넘으면 멈춘다."""
        if self.state.mode is not Mode.DETOUR:
            return Step()  # 돌려준 뒤나 멈춘 뒤의 결과는 정상
        self.resends += 1
        if self.resends > MAX_RESENDS:
            self.state.mode, self.state.detour = Mode.STOPPED, None
            return Step(Action.CANCEL, note='detour goal lost too often, stopping')
        return Step(
            Action.SEND, self.state.detour.path, 'detour goal lost, sending again'
        )
