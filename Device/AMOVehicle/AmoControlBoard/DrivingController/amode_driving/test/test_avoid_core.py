"""test/test_avoid_core.py - avoid_core.py 시나리오 테스트 (ROS 없음)

역할: 스캔 점과 로봇 위치를 차례로 넣었을 때 판단부가 정해진 할 일을 내는지 확인한다.
확인 항목: 장애물 -> 회피 경로 보내기 -> 지나감 -> 돌려주기, 반대 방향 차로면 멈추고
          새 목적지까지 그대로 있기, 주행 중이 아니면 아무것도 안 하기, 같은 스캔을 두 번
          세지 않기, 3 칸 미만이면 기다리기, 회피 경로가 다시 막히면 다시 만들기 또는 멈추기, 주행이 밀려나면 다시 보내기
시험 환경: 길이 2 m 직선 2 차로 가짜 지도. 장애물은 경로 1.0 m 지점의 폭 8 cm 물체
실행: python3 -m pytest -q test/test_avoid_core.py
"""

# --- 외부 라이브러리 ---
import numpy as np  # 점 배열

# --- 시험 대상 ---
from amode_driving.avoid_core import AvoidCore  # 판단부
from amode_driving.avoid_geometry import WallMap, lane_segments  # 지도 벽, 차로 엣지
from amode_driving.avoid_state import Action, Mode, StateConfig  # 할 일, 상태
from amode_driving.detour_path import DetourConfig  # 회피 기준값
from amode_driving.lane_graph import LaneGraph  # 기존 차로 그래프
from amode_driving.obstacle_points import PointsConfig  # 감지 기준값

# 내 차로: x 축을 따라 (0, 0) 에서 (2, 0) 까지 2 cm 간격
STRAIGHT = np.column_stack((np.arange(0.0, 2.001, 0.02), np.zeros(101)))
# 차로 2 개: y 0 (내 차로) 과 왼쪽 0.195 m 옆 차로
NODES = {0: (0.0, 0.0), 1: (2.0, 0.0), 2: (0.0, 0.195), 3: (2.0, 0.195)}
SAME_WAY = lane_segments(LaneGraph(NODES, [(0, 1, False), (2, 3, False)]))  # 같은 방향
ONCOMING = lane_segments(LaneGraph(NODES, [(0, 1, False), (3, 2, False)]))  # 반대 방향
# 경로 1.0 m 지점 차로 가운데의 폭 8 cm 물체 앞면 (라이다에 보이는 점)
BOX = np.array([[1.005, y] for y in np.linspace(-0.04, 0.04, 9)])
ROBOT = (0.30, 0.0)  # 로봇 위치: 경로 0.30 m 지점, 차로 가운데


# === 시험용 판단부 ===
def make_core(
    lanes=SAME_WAY, with_inputs: bool = True, right_row: int = 18
) -> AvoidCore:
    """오른쪽 벽(기본 y -0.13), 왼쪽 벽 y 0.31 인 지도와 직선 경로를 넣은 판단부."""
    core = AvoidCore(lanes, PointsConfig(), DetourConfig(), StateConfig())
    if with_inputs:
        occupied = np.zeros((50, 120), dtype=bool)  # 2.4 x 1 m, 칸 크기 2 cm
        occupied[right_row] = True  # 오른쪽 벽 (행 18 = y -0.14 ~ -0.12)
        occupied[40] = True  # 왼쪽 벽 (옆 차로 너머)
        core.set_map(WallMap(occupied, ~occupied, 0.02, (-0.2, -0.5)))
        core.set_path(STRAIGHT)
    return core


def see_box(core: AvoidCore, times: int, now: float = 0.0, robot=ROBOT):
    """장애물이 보이는 스캔을 times 번 넣고, 넣을 때마다 tick 한 결과의 목록."""
    steps = []
    for i in range(times):
        core.add_scan(BOX)
        steps.append(core.tick(now + 0.1 * i, robot, driving=True))
    return steps


# === 회피하고 돌려주기 ===
def test_obstacle_then_detour_then_handback() -> None:
    """스캔 3 번째에 회피 경로를 보내고, 원래 차로로 돌아온 지점을 지나면 돌려준다."""
    core = make_core()
    steps = see_box(core, 3)
    # 칸은 3 번 찍혀야 쓰이므로 1, 2 번째 스캔에서는 아직 아무것도 안 함
    assert [s.action for s in steps] == [Action.NONE, Action.NONE, Action.SEND]
    assert core.state.mode is Mode.DETOUR
    assert np.allclose(steps[2].path[-1], STRAIGHT[-1])  # 보낸 경로는 목적지까지 이어짐
    assert np.abs(steps[2].path[:, 1]).max() >= 0.14  # 옆으로 14 cm 넘게 비킴
    s_return = core.state.detour.s_return
    assert core.tick(5.0, (s_return - 0.05, 0.02), True).action is Action.NONE  # 아직
    assert core.tick(6.0, (s_return + 0.02, 0.0), True).action is Action.HANDBACK
    assert core.state.mode is Mode.WATCH
    assert len(core.counter.cells(1)) == 0  # 지나온 장애물 칸은 지워짐


# === 멈추기 ===
def test_oncoming_lane_stops_until_a_new_goal() -> None:
    """옆 차로가 반대 방향이고 오른쪽이 벽이면 멈춘다. 새 목적지 전에는 그대로 있는다."""
    core = make_core(ONCOMING)
    steps = see_box(core, 3)
    assert steps[2].action is Action.CANCEL and steps[2].path is None
    assert core.state.mode is Mode.STOPPED
    assert see_box(core, 3, now=1.0)[-1].action is Action.NONE  # 스스로 다시 출발 안 함
    core.new_goal()  # 사용자가 목적지를 다시 줌
    assert core.state.mode is Mode.WATCH
    assert see_box(core, 3, now=2.0)[-1].action is Action.CANCEL  # 그대로면 다시 멈춤


# === 아무것도 하지 않는 경우 ===
def test_nothing_while_not_driving() -> None:
    """follow_path 주행이 없으면(서 있으면) 장애물이 보여도 넘겨받지 않는다."""
    core = make_core()
    for _ in range(5):
        core.add_scan(BOX)
        assert core.tick(0.0, ROBOT, driving=False).action is Action.NONE
    assert core.state.mode is Mode.WATCH


def test_nothing_without_map_or_path() -> None:
    """지도나 경로를 아직 못 받았으면 아무것도 안 한다 (시작 직후)."""
    core = make_core(with_inputs=False)
    assert [s.action for s in see_box(core, 4)] == [Action.NONE] * 4


def test_waits_until_three_cells_are_seen() -> None:
    """장애물이 2 칸만 보이면 크기를 믿을 수 없으므로 더 보일 때까지 경로를 만들지 않는다."""
    core = make_core()
    edge = np.vstack((BOX[:2], BOX[:2] + [0.002, 0.0]))  # 점 4 개가 끝의 2 칸에만 찍힘
    for i in range(5):
        core.add_scan(edge)
        assert core.tick(0.1 * i, ROBOT, driving=True).action is Action.NONE
    assert core.confirm.count == 5  # 확정은 됐지만 칸이 모자라 기다리는 중
    assert see_box(core, 3, now=1.0)[-1].action is Action.SEND  # 다 보이면 만든다


def test_missing_lists_the_inputs_not_received_yet() -> None:
    """못 받은 입력의 이름을 알려 준다 (노드가 조용히 기다리지 않고 로그를 내기 위함)."""
    core = make_core(with_inputs=False)
    assert core.missing(has_pose=False).count(',') == 3  # 지도, 경로, 로봇 위치, 스캔
    core = make_core()
    assert core.missing(has_pose=True) == 'Waiting for: scan (/scan with TF map->lidar)'
    core.add_scan(BOX)
    assert core.missing(has_pose=True) == ''


def test_one_scan_is_not_counted_twice() -> None:
    """스캔 하나로 tick 을 여러 번 해도 확정되지 않는다 (스캔보다 판단 주기가 빠를 때)."""
    core = make_core()
    core.add_scan(BOX)
    for i in range(5):
        assert core.tick(0.1 * i, ROBOT, driving=True).action is Action.NONE
    assert core.confirm.count == 1


# === 회피 중 ===
def block_detour(core: AvoidCore) -> None:
    """지금 회피 경로 위(경로 1.0 m 지점)에 새 장애물을 3 번 보이게 한다."""
    detour = core.state.detour
    spot = detour.poses[np.argmin(np.abs(detour.s - 1.0))]  # 회피 경로 위 한 점
    for _ in range(3):
        core.add_scan(np.vstack((BOX, spot + [[0.0, 0.0], [0.0, 0.01]])))


def test_rebuild_to_the_other_side_when_the_detour_gets_blocked() -> None:
    """회피 경로가 새 장애물로 막히면 0.5 초 뒤 반대쪽으로 비키는 경로를 다시 보낸다."""
    core = make_core(right_row=2)  # 오른쪽 벽을 멀리 둬 양쪽 다 비킬 수 있음
    see_box(core, 3)
    first = core.state.detour.offset_m
    block_detour(core)
    assert core.tick(0.4, ROBOT, True).action is Action.NONE  # 0.5 초 전에는 기다림
    assert core.tick(1.0, ROBOT, True).action is Action.SEND
    assert core.state.detour.offset_m * first < 0  # 처음과 반대쪽
    assert core.state.builds == 2


def test_stop_when_the_detour_gets_blocked_and_no_side_is_left() -> None:
    """가운데는 처음 장애물, 왼쪽은 새 장애물, 오른쪽은 벽이면 회피 중에도 멈춘다."""
    core = make_core()
    see_box(core, 3)
    block_detour(core)
    assert core.tick(1.0, ROBOT, True).action is Action.CANCEL
    assert core.state.mode is Mode.STOPPED


def test_lost_goal_is_sent_again_three_times() -> None:
    """회피 중 내 주행이 밀려나면 같은 경로를 3 번까지 다시 보내고, 넘으면 멈춘다."""
    core = make_core()
    assert core.lost().action is Action.NONE  # 감시 중의 결과는 무시
    sent = see_box(core, 3)[2]
    for _ in range(3):
        again = core.lost()
        assert again.action is Action.SEND and np.array_equal(again.path, sent.path)
    assert core.lost().action is Action.CANCEL
    assert core.state.mode is Mode.STOPPED
