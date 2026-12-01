"""Exercise late acceptance and cancellation without creating ROS action clients."""

from concurrent.futures import Future
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest
from nav_msgs.msg import Path

from amode_manual_trial import route_actions


@dataclass
class Client:
    requests: list[Any] = field(default_factory=list)
    futures: list[Future] = field(default_factory=list)

    def call_async(self, request: Any) -> Future:
        self.requests.append(request)
        self.futures.append(Future())
        return self.futures[-1]

    send_goal_async = call_async

    def server_is_ready(self) -> bool:
        return True

    service_is_ready = server_is_ready


@dataclass
class Handle:
    accepted: bool = True
    cancellations: int = 0
    terminal: Future = field(default_factory=Future)

    def get_result_async(self) -> Future:
        return self.terminal

    def cancel_goal_async(self) -> Future:
        self.cancellations += 1
        return Future()


@pytest.fixture
def trial(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    clients = {name: Client() for name in ('graph', 'compute_route', 'follow_path')}
    monkeypatch.setattr(
        route_actions,
        'ActionClient',
        lambda _n, _a, name: clients[name.rsplit('/', 1)[1]],
    )
    node = SimpleNamespace(create_client=lambda *_: clients['graph'])
    planned, finished, faults = [], [], []
    actions = route_actions.RouteActions(
        node,
        lambda r, token: planned.append((r, token)),
        finished.append,
        faults.append,
    )
    return SimpleNamespace(
        actions=actions,
        graph=clients['graph'],
        route=clients['compute_route'],
        follow=clients['follow_path'],
        planned=planned,
        finished=finished,
        faults=faults,
    )


def result() -> SimpleNamespace:
    return SimpleNamespace(status=4, result=SimpleNamespace(error_code=0, path=Path()))


def test_route_planning_is_serialized_and_never_starts_follow(trial) -> None:
    a = trial.actions
    a.plan('/tmp/graph.json', 3, 7, 42)
    assert not trial.route.requests and not trial.follow.requests
    trial.graph.futures[-1].set_result(SimpleNamespace(success=True))
    a.tick()
    goal = trial.route.requests[-1]
    assert (goal.start_id, goal.goal_id, goal.use_start) == (3, 7, True)
    handle = Handle()
    trial.route.futures[-1].set_result(handle)
    a.tick()
    assert not a.idle and not trial.planned
    answer = result()
    handle.terminal.set_result(answer)
    a.tick()
    assert a.idle and trial.planned == [(answer.result, 42)]
    assert not trial.follow.requests and not trial.finished and not trial.faults


def test_cancel_before_follow_acceptance_waits_for_terminal_result(trial) -> None:
    a = trial.actions
    a.drive(Path())
    a.cancel()
    handle = Handle()
    trial.follow.futures[-1].set_result(handle)
    a.tick()
    assert handle.cancellations == 1 and not a.following
    with pytest.raises(RuntimeError):
        a.plan('/tmp/replacement.json', 0, 1, 2)
    a.tick()
    assert handle.cancellations == 1 and not a.idle
    handle.terminal.set_result(result())
    a.tick()
    assert a.idle and not trial.finished and not trial.planned
    a.plan('/tmp/replacement.json', 0, 1, 2)
    assert len(trial.graph.requests) == 1


def test_active_follow_forbids_graph_replacement_until_result(trial) -> None:
    a = trial.actions
    a.drive(Path())
    handle = Handle()
    trial.follow.futures[-1].set_result(handle)
    a.tick()
    assert a.following
    with pytest.raises(RuntimeError):
        a.plan('/tmp/replacement.json', 0, 1, 2)
    assert not trial.graph.requests
    handle.terminal.set_result(result())
    a.tick()
    assert a.idle and len(trial.finished) == 1


def test_timed_out_follow_acceptance_is_still_cancelled(trial, monkeypatch) -> None:
    clock = [100.0]
    monkeypatch.setattr(
        route_actions, 'time', SimpleNamespace(monotonic=lambda: clock[0])
    )
    a = trial.actions
    a.drive(Path())
    clock[0] = 110.1
    a.tick()
    assert len(trial.faults) == 1 and not a.following and not a.idle
    a.tick()
    assert len(trial.faults) == 1
    late = Handle()
    trial.follow.futures[-1].set_result(late)
    a.tick()
    assert late.cancellations == 1 and not a.following
    late.terminal.set_result(result())
    a.tick()
    assert not trial.finished and not a.idle
    with pytest.raises(RuntimeError):
        a.plan('/tmp/replacement.json', 0, 1, 2)


def test_aborted_route_success_does_not_deliver_old_plan(trial) -> None:
    a = trial.actions
    a.plan('/tmp/graph.json', 0, 1, 9)
    trial.graph.futures[-1].set_result(SimpleNamespace(success=True))
    a.tick()
    handle = Handle()
    trial.route.futures[-1].set_result(handle)
    a.tick()
    a.cancel()
    handle.terminal.set_result(result())
    a.tick()
    assert a.idle and not trial.planned and not trial.follow.requests


def test_cancel_during_graph_load_does_not_start_late_route(trial) -> None:
    a = trial.actions
    a.plan('/tmp/graph.json', 0, 1, 9)
    a.cancel()
    trial.graph.futures[-1].set_result(SimpleNamespace(success=True))
    a.tick()
    assert a.idle and not trial.route.requests and not trial.follow.requests


@pytest.mark.parametrize('failure', [False, RuntimeError('service disconnected')])
def test_graph_failure_cannot_start_any_navigation(trial, failure) -> None:
    a = trial.actions
    a.plan('/tmp/graph.json', 0, 1, 9)
    future = trial.graph.futures[-1]
    if isinstance(failure, Exception):
        future.set_exception(failure)
    else:
        future.set_result(SimpleNamespace(success=failure))
    a.tick()
    assert not a.idle and len(trial.faults) == 1
    assert not trial.route.requests and not trial.follow.requests
    with pytest.raises(RuntimeError):
        a.drive(Path())
