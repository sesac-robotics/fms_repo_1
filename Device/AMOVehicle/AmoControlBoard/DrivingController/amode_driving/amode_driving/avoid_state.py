"""amode_driving/avoid_state.py - 장애물 회피 상태 판단 (ROS 없음)

역할: 지금 무엇을 해야 하는지 정한다 (회피 경로 보내기, 멈추기, 주행 돌려주기).
상태: WATCH   - lane_planner 가 주행 중. 앞에 장애물이 있는지 지켜봄
      DETOUR  - 회피 경로로 주행 중
      STOPPED - 회피 경로를 만들 수 없어 멈춤. 새 목적지가 올 때까지 그대로 있음
입력: 지금 시각(초), 장애물 확정 여부, 앞쪽 회피 경로가 막혔는지, 만든 회피 경로(Detour)
출력: Action (NONE, SEND, CANCEL, HANDBACK). 실제로 보내는 일은 2단계의 노드가 한다.
흐름: 1) wants_build 가 True 면 부른 쪽이 detour_path.build_detour 로 경로를 만든다
      2) on_build 에 결과를 넣는다. 경로가 있으면 SEND, 없으면 CANCEL(멈춤)
      3) on_progress 에 로봇 위치를 넣는다. 원래 차로로 돌아온 지점을 지나면 HANDBACK
      회피 중 다시 만들기는 0.5 초에 한 번, 장애물 하나에 6 번까지. 넘으면 멈춘다.
확인: python3 -m pytest -q test/test_avoid_state.py
"""

# --- 표준 라이브러리 ---
from dataclasses import dataclass  # 설정 묶음
from enum import Enum  # 상태·행동 이름

# --- 이 패키지 ---
from amode_driving.detour_path import Detour  # 회피 경로 자료형


# === 상태와 행동 ===
class Mode(Enum):
    WATCH = 'watch'  # lane_planner 가 주행, 장애물 감시
    DETOUR = 'detour'  # 회피 경로로 주행
    STOPPED = 'stopped'  # 회피 경로가 없어 멈춤, 새 목적지를 기다림


class Action(Enum):
    NONE = 'none'  # 할 일 없음
    SEND = 'send'  # 회피 경로를 컨트롤러에 보냄
    CANCEL = 'cancel'  # 지금 주행을 취소해 로봇을 멈춤
    HANDBACK = 'handback'  # 주행을 lane_planner 에 돌려줌


@dataclass(frozen=True)
class StateConfig:
    rebuild_period_s: float = 0.5  # 회피 경로를 다시 만드는 가장 짧은 간격(초)
    max_builds: int = 6  # 장애물 하나에 만들 수 있는 횟수, 넘으면 멈춤


# === 상태 판단 ===
class AvoidState:
    """회피 상태를 기억한다. 경로 만들기는 부른 쪽이 한다."""

    def __init__(self, cfg: StateConfig) -> None:
        self.cfg = cfg
        self.reset()

    def reset(self) -> None:
        """감시 상태로 돌아간다. 새 목적지가 오면 부른다."""
        self.mode = Mode.WATCH
        self.detour: Detour | None = None  # 지금 주행 중인 회피 경로
        self.builds = 0  # 이번 장애물에 만든 횟수
        self.built_at = 0.0  # 마지막으로 만든 시각

    def wants_build(self, now: float, confirmed: bool, blocked_ahead: bool) -> bool:
        """지금 회피 경로를 만들어야 하면 True."""
        if self.mode is Mode.WATCH:
            return confirmed  # 장애물이 확정되면 만든다
        if self.mode is Mode.DETOUR and blocked_ahead:  # 회피 경로가 다시 막힘
            return now - self.built_at >= self.cfg.rebuild_period_s
        return False  # 멈춘 상태에서는 만들지 않음

    def on_build(self, now: float, detour: Detour | None) -> Action:
        """만든 결과를 받는다. 경로가 없거나 횟수를 넘으면 멈춘다."""
        if detour is None or self.builds >= self.cfg.max_builds:
            self.mode, self.detour = Mode.STOPPED, None
            return Action.CANCEL
        self.mode, self.detour = Mode.DETOUR, detour
        self.builds += 1
        self.built_at = now
        return Action.SEND

    def on_progress(self, s_robot: float) -> Action:
        """로봇이 원래 차로로 돌아온 지점을 지나면 주행을 돌려준다."""
        if self.mode is Mode.DETOUR and s_robot > self.detour.s_return:
            self.reset()
            return Action.HANDBACK
        return Action.NONE
