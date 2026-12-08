"""test/test_lane_avoid_node.py - lane_avoid_node.py 의 이름 충돌 검사 (ROS 가 있을 때만 실행)

역할: LaneAvoid 가 self.<이름> 으로 만드는 값과 함수 이름이 rclpy Node 가 이미 쓰는 이름과
      겹치지 않는지 확인한다. 겹치면 노드가 뜨자마자 죽는다.
      (2026-12-08 실제 사례: self.handle 이 Node.handle 과 겹쳐 AttributeError)
방법: 노드 소스를 읽기만 해서 이름을 모으고 dir(rclpy.node.Node) 와 비교한다. 노드를 띄우지 않는다.
실행: source /opt/ros/jazzy/setup.bash 뒤 python3 -m pytest -q test/test_lane_avoid_node.py
      (rclpy 가 없는 환경에서는 건너뜀으로 표시됨)
"""

# --- 표준 라이브러리 ---
import ast  # 소스에서 이름 모으기
from pathlib import Path  # 노드 소스 경로

# --- 외부 라이브러리 ---
import pytest  # rclpy 가 없으면 건너뛰기

SOURCE = Path(__file__).resolve().parents[1] / 'amode_driving' / 'lane_avoid_node.py'


def own_names() -> set[str]:
    """LaneAvoid 안에서 정의한 함수 이름과 self.<이름> = 으로 값을 넣는 이름."""
    tree = ast.parse(SOURCE.read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    names = {n.name for n in cls.body if isinstance(n, ast.FunctionDef)}
    for node in ast.walk(cls):
        owner = getattr(node, 'value', None)
        stored = isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
        if stored and isinstance(owner, ast.Name) and owner.id == 'self':
            names.add(node.attr)
    return names - {'__init__'}


def test_no_name_shadows_rclpy_node() -> None:
    """노드가 쓰는 이름 가운데 rclpy Node 의 이름(handle, executor, clients 등)이 없어야 한다."""
    node_module = pytest.importorskip('rclpy.node')  # ROS 가 없으면 건너뜀
    clash = own_names() & set(dir(node_module.Node))
    assert not clash, f'rclpy Node 와 겹치는 이름: {sorted(clash)}'
