"""test/test_avoid_state.py - avoid_state.py 단위 테스트 (ROS 없음)

역할: 회피 상태(WATCH, DETOUR, STOPPED)가 정해진 흐름대로 바뀌는지 확인한다.
확인 항목: 장애물 확정 때만 경로 만들기, 경로가 있으면 보내기, 없으면 멈추고 새 목적지까지
          그대로 있기, 다시 만들기 간격 0.5 초, 6 번을 넘으면 멈추기, 돌아온 뒤 주행 돌려주기
실행: python3 -m pytest -q test/test_avoid_state.py
"""

# --- 외부 라이브러리 ---
import numpy as np  # 빈 배열

# --- 시험 대상 ---
from amode_driving.avoid_state import Action, AvoidState, Mode, StateConfig  # 상태 판단
from amode_driving.detour_path import Detour  # 회피 경로 자료형

EMPTY = np.zeros((0, 2))
# 시험용 회피 경로: 옆 0.16 m, 여유 0.03 m, 원래 차로로 돌아온 지점 s 1.37 m
DETOUR = Detour(EMPTY, EMPTY, np.zeros(0), np.zeros(0), 0.16, 0.03, 1.37)


# === 감시 상태 ===
def test_watch_builds_only_when_confirmed() -> None:
    """감시 중에는 장애물이 확정됐을 때만 회피 경로를 만든다."""
    state = AvoidState(StateConfig())
    assert state.wants_build(0.0, confirmed=False, blocked_ahead=False) is False
    assert state.wants_build(0.0, confirmed=True, blocked_ahead=False) is True


# === 경로를 만든 결과 ===
def test_detour_found_sends_it() -> None:
    """회피 경로가 만들어지면 SEND 를 내고 회피 상태가 된다."""
    state = AvoidState(StateConfig())
    assert state.on_build(1.0, DETOUR) is Action.SEND
    assert state.mode is Mode.DETOUR and state.detour is DETOUR


def test_no_detour_stops_until_a_new_goal() -> None:
    """회피 경로가 없으면 CANCEL(멈춤). 멈춘 뒤에는 스스로 다시 출발하지 않는다."""
    state = AvoidState(StateConfig())
    assert state.on_build(1.0, None) is Action.CANCEL
    assert state.mode is Mode.STOPPED
    # 그대로 멈춤
    assert state.wants_build(9.0, confirmed=True, blocked_ahead=True) is False
    state.reset()  # 새 목적지가 온 경우
    assert state.wants_build(9.0, confirmed=True, blocked_ahead=False) is True


# === 회피 중 다시 만들기 ===
def test_rebuild_waits_for_the_period() -> None:
    """회피 중에는 앞이 다시 막혔을 때만, 그리고 0.5 초가 지난 뒤에만 다시 만든다."""
    state = AvoidState(StateConfig())
    state.on_build(1.0, DETOUR)  # 1.0 초에 만듦
    # 안 막힘
    assert state.wants_build(1.2, confirmed=True, blocked_ahead=False) is False
    # 0.2 초 뒤
    assert state.wants_build(1.2, confirmed=True, blocked_ahead=True) is False
    # 0.5 초 뒤
    assert state.wants_build(1.5, confirmed=True, blocked_ahead=True) is True


def test_too_many_builds_stops() -> None:
    """장애물 하나에 6 번까지만 만든다. 7 번째는 멈춘다 (끝없이 다시 만드는 것 방지)."""
    state = AvoidState(StateConfig())
    for i in range(6):
        assert state.on_build(float(i), DETOUR) is Action.SEND
    assert state.on_build(6.0, DETOUR) is Action.CANCEL
    assert state.mode is Mode.STOPPED


# === 주행 돌려주기 ===
def test_handback_after_the_return_point() -> None:
    """원래 차로로 돌아온 지점(s 1.37)을 지나면 HANDBACK 을 내고 감시 상태로 돌아간다."""
    state = AvoidState(StateConfig())
    assert state.on_progress(2.0) is Action.NONE  # 회피 중이 아니면 돌려줄 것이 없음
    state.on_build(1.0, DETOUR)
    assert state.on_progress(1.30) is Action.NONE  # 아직 돌아오는 중
    assert state.on_progress(1.38) is Action.HANDBACK  # 지남
    assert state.mode is Mode.WATCH and state.builds == 0  # 횟수도 처음으로
