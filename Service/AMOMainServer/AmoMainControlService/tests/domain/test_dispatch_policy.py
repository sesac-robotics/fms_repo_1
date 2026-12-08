from datetime import UTC, datetime, timedelta

from amo_main_control.domain.dispatch_policy import (
    Candidate,
    EnergyRule,
    QueuedRequest,
    pick,
    service_order,
    unavailable_reason,
)
from amo_main_control.domain.enums import VehicleState, WaitReason


def vehicle(vid: int, **changes) -> Candidate:
    values = {
        'vehicle_id': vid,
        'state': VehicleState.IDLE,
        'dispatch_enabled': True,
        'connected': True,
        'paused': False,
        'has_open_dispatch': False,
        'battery_percent': 90.0,
        'pickup_eta_s': 30.0,
    }
    values.update(changes)
    return Candidate(**values)


def test_earliest_pickup_wins_not_the_first_listed() -> None:
    decision = pick(
        [vehicle(1, pickup_eta_s=50.0), vehicle(2, pickup_eta_s=20.0)], 60, 60
    )
    assert decision.vehicle_id == 2
    assert decision.rejected[1].startswith('LATER_ETA')


def test_tie_goes_to_more_battery() -> None:
    decision = pick(
        [vehicle(1, battery_percent=60.0), vehicle(2, battery_percent=80.0)], 60, 60
    )
    assert decision.vehicle_id == 2


def test_returning_vehicle_can_be_reassigned_but_charging_cannot() -> None:
    decision = pick(
        [
            vehicle(1, state=VehicleState.CHARGING, pickup_eta_s=1.0),
            vehicle(2, state=VehicleState.TO_DEPOT),
        ],
        60,
        60,
    )
    assert decision.vehicle_id == 2
    assert decision.rejected[1] == 'STATE_CHARGING'


def test_not_enough_battery_gives_battery_limit_wait() -> None:
    rule = EnergyRule(min_percent=25.0, drain_percent_per_min=1.0)
    # 30 s to pickup + 60 s + 60 s = 2.5 min -> 27.5 % needed.
    decision = pick([vehicle(1, battery_percent=27.0)], 60, 60, rule)
    assert decision.vehicle_id is None
    assert decision.wait_reason is WaitReason.BATTERY_LIMIT


def test_no_candidate_gives_no_available_vehicle() -> None:
    decision = pick(
        [vehicle(1, connected=False), vehicle(2, has_open_dispatch=True)], 60, 60
    )
    assert decision.vehicle_id is None
    assert decision.wait_reason is WaitReason.NO_AVAILABLE_VEHICLE
    assert decision.rejected == {1: 'NOT_CONNECTED', 2: 'BUSY'}


def test_requests_are_served_in_receive_order() -> None:
    t0 = datetime(2026, 12, 8, tzinfo=UTC)
    queue = [
        QueuedRequest(7, t0 + timedelta(seconds=2)),
        QueuedRequest(5, t0),
        QueuedRequest(6, t0),
    ]
    assert service_order(queue) == [5, 6, 7]


def test_screen_reason_says_why_a_vehicle_cannot_take_a_ride() -> None:
    rule = EnergyRule()
    cases = {
        'DISPATCH_DISABLED': vehicle(1, dispatch_enabled=False, connected=False),
        'NOT_CONNECTED': vehicle(1, connected=False),
        'PAUSED': vehicle(1, paused=True),
        'STATE_CHARGING': vehicle(1, state=VehicleState.CHARGING),
        'BATTERY_UNKNOWN': vehicle(1, battery_percent=None),
        'BATTERY_LOW': vehicle(1, battery_percent=rule.min_percent - 1),
    }
    for reason, candidate in cases.items():
        assert unavailable_reason(candidate, rule) == reason
    assert unavailable_reason(vehicle(1), rule) is None
    busy = vehicle(1, has_open_dispatch=True, state=VehicleState.TO_DEST)
    assert unavailable_reason(busy, rule) is None  # Serving a ride is no fault.
