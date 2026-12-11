"""Hardware-independent SignalKit command limits and IF-11 retry deadlines."""

import pytest

from amo_main_control.domain.enums import ResultCode, VehicleEventType, VehicleState
from amo_main_control.domain.report_check import Report, VehicleView, check_report
from amo_main_control.domain.signals import Pending, check_command


def test_signal_deadline_and_plan_bounds() -> None:
    command = Pending(1, 'HOLD ALL_RED', 100)
    assert command.poll(101.9) == 'WAIT'
    assert [command.poll(t) for t in (102, 104, 106, 108)] == ['SEND'] * 4
    assert command.poll(109.99) == 'WAIT'
    assert command.poll(110) == 'TIMEOUT'
    assert command.attempts == 5
    for text in (
        'AUTO',
        'HOLD NORTH_GREEN',
        'PLAN 3000 4000 2000 1000',
        'PLAN 3000 4000 2000 1000 2500 0',
    ):
        check_command(text)
    for text in (
        'HOLD GREEN',
        'PLAN 3000 4000 1999 1000',
        'PLAN 3000 4000 2000 1000 2500 1',
        'AUTO\n',
    ):
        with pytest.raises(ValueError):
            check_command(text)


@pytest.mark.parametrize(
    ('charge', 'held', 'allowed'),
    [(None, False, False), (69.9, False, False), (70, True, False), (70, False, True)],
)
def test_bay_release_and_battery_are_separate(charge, held, allowed) -> None:
    view = VehicleView(
        'aa', {}, VehicleState.CHARGING, battery_percent=charge, bay_reserved=held
    )
    report = Report(
        'car',
        'ready',
        1,
        'aa',
        1,
        event_type=VehicleEventType.STATE_CHANGED,
        state_from=VehicleState.CHARGING,
        state_to=VehicleState.IDLE,
    )
    assert (check_report(report, view, set()) == ResultCode.APPLIED) == allowed
