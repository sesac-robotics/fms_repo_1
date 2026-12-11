"""Read-only IF-03 detail screens, updated in place while the car moves."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
from samples import SNAPSHOT

from amo_admin.model import parse
from amo_admin.ui.vehicles import VehiclePanel

NOW = datetime(2026, 12, 11, 7, 0, 5, tzinfo=UTC)


@pytest.fixture
def panel(qtbot):
    widget = VehiclePanel()
    widget.resize(469, 356)
    qtbot.addWidget(widget)
    widget.show()
    return widget


def _details() -> dict:
    records = deepcopy(SNAPSHOT)
    records['vehicles'][0].update(
        batteryLevel='OK',
        batteryVoltageV=7.48,
        stateSince=NOW.isoformat(),
        positionAt=(NOW - timedelta(seconds=6)).isoformat(),
        lastReportAt=NOW.isoformat(),
        reportedState='IDLE',
    )
    records['requests'][0].update(
        passengerName='김민지',
        vehicleNo='PINKY-01',
        serviceType='ONE_WAY',
        receivedAt=NOW.isoformat(),
        assignedAt=NOW.isoformat(),
        dispatchId=52,
        pickupEtaS=38,
    )
    return records


def _values(table) -> dict[str, str]:
    return {
        table.item(i, 0).text(): table.item(i, 1).text()
        for i in range(table.rowCount())
    }


@pytest.mark.parametrize(
    ('code', 'expected'),
    [('ONE_WAY', '택시'), ('RENT', '렌터카'), ('CARGO', '화물'), (None, '유형 미확인')],
)
def test_assignment_shows_only_current_service(panel, code, expected) -> None:
    data = _details()
    data['requests'][0].update(serviceType=code, rentalDurationS=3600)
    panel.show_snapshot(parse(data), 1, NOW)
    assert expected in panel.trip.text()
    fields = _values(panel.views.assignment)
    assert fields['고객'] == '김민지' and fields['구간'] == '역·상가 → 병원'
    assert '52' in fields['호출 · 배차 ID']
    assert '38초' in fields['배정 시 예상']
    assert ('대여 시간' in fields) == (code == 'RENT')
    data['requests'][0]['status'] = 'COMPLETED'
    panel.show_snapshot(parse(data), 1, NOW)
    assert not panel.trip.text() and '고객' not in _values(panel.views.assignment)


def test_last_report_and_older_position_are_separate(panel, qtbot) -> None:
    data = _details()
    panel.show_snapshot(parse(data), 1, NOW)
    facts = panel.views.telemetry
    fields = _values(facts)
    assert '7.480 V' in fields['배터리']
    assert '최근값 확인 필요' in fields['위치'] and '0초 전' in fields['최근 보고']
    assert fields['관제 상태'] == '승차지 이동' and fields['차량 보고 상태'] == '대기'
    bar = facts.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0)
    bar.setValue(20)
    data['vehicles'][0].update(xM=0.8432, positionAt=NOW.isoformat())
    panel.show_snapshot(parse(data), 1, NOW)
    assert _values(facts)['위치'].startswith('X 0.8432')
    assert '최근값 확인 필요' not in _values(facts)['위치']
    assert bar.value() == 20


def test_bay_states_do_not_imply_release_or_charging(panel) -> None:
    data = _details()
    current = data['vehicles'][2]
    current.update(connection='CONNECTED', needsOperator=False, status='CHARGING')
    current['bay'] = dict(
        place='C3',
        purpose='CHARGE',
        status='OCCUPIED',
        enteredAt=NOW.isoformat(),
        allocatedAt=NOW.isoformat(),
    )
    panel.show_snapshot(parse(data), 3, NOW)
    panel.views.setCurrentWidget(panel.views.assignment)
    assert '입차 확인' in panel.notice.text() and '충전 중' not in panel.notice.text()
    for code, expected in [
        ('CHARGING', '충전 중'),
        ('FAULT', '충전 오류'),
        ('ENDED', '출차 대기'),
    ]:
        current['bay']['status'] = code
        panel.show_snapshot(parse(data), 3, NOW)
        assert panel.views.currentWidget() is panel.views.assignment
        assert (
            expected in panel.notice.text()
            and 'C3' in _values(panel.views.assignment)['차고']
        )
        assert panel.vehicle.charger_fault == (code == 'FAULT')
    current['bay'] = None
    panel.show_snapshot(parse(data), 3, NOW)
    assert panel.notice.isHidden() and '입차 확인' not in _values(
        panel.views.assignment
    )


def test_history_is_vehicle_scoped_and_cleared_on_disconnect_from_fleet(panel) -> None:
    data = _details()
    data['events'].append(
        dict(
            id=11,
            type='SLOT_RELEASED',
            vehicle='PINKY-01',
            time=NOW.isoformat(),
            detail='MAIN_CONTROL',
        )
    )
    snapshot = parse(data)
    panel.show_snapshot(snapshot, 1, NOW)
    panel.views.setCurrentWidget(panel.views.history)
    panel.show_snapshot(snapshot, 1, NOW)
    assert panel.views.currentWidget() is panel.views.history
    records = panel.views.history
    assert records.rowCount() == 3
    assert '출차 확인' in records.item(0, 1).text()
    assert '명령 #30' in records.item(1, 1).text()
    panel.show_snapshot(snapshot, 2, NOW)
    assert panel.views.currentWidget() is panel.views.telemetry
    assert records.rowCount() == 2 and '명령 #29' in records.item(1, 1).text()
    assert not panel.trip.text() and '장애물' in panel.notice.text()
    panel.show_snapshot(parse({}), 2, NOW)
    assert records.rowCount() == panel.views.assignment.rowCount() == 0
    assert panel.views.currentWidget() is panel.table and not panel.vehicle
