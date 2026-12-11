"""The FMS live arrival display belongs to a single moving position sample."""

from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from samples import SNAPSHOT
from test_window import FakeApi

from amo_admin.model import parse
from amo_admin.road_map import load
from amo_admin.ui.arrival import ArrivalLabel, arrival
from amo_admin.ui.window import MainWindow

SAMPLE = datetime(2026, 12, 11, 7, 4, 56, tzinfo=UTC)


def _data(sample: datetime = SAMPLE) -> dict:
    data = deepcopy(SNAPSHOT)
    stamp = sample.isoformat()
    data['vehicles'][0].update(
        lastReportAt=stamp,
        positionAt=stamp,
        reportedState='TO_PICKUP',
    )
    data['requests'][0].update(
        vehicleNo='PINKY-01',
        serviceType='ONE_WAY',
        servicePhase='TO_PICKUP',
        dispatchId=42,
        assignedAt=stamp,
        arrivalTarget='PICKUP',
        arrivalEtaS=12,
        arrivalReportedAt=stamp,
        pickupEtaS=58,
    )
    return data


def test_seconds_are_measured_from_the_report_and_not_restarted_by_polls() -> None:
    snapshot = parse(_data())
    ride, car = snapshot.requests[0], snapshot.vehicles[0]
    due = (SAMPLE + timedelta(seconds=12)).astimezone()
    for age, count in ((0, 12), (1, 11), (2, 10)):
        result = arrival(ride, car, SAMPLE + timedelta(seconds=age))
        assert result == (f'승차 예정 · {due:%H:%M:%S} ({count}초)', 1000)
    assert arrival(ride, car, SAMPLE + timedelta(seconds=3)) is None
    assert arrival(ride, car, SAMPLE - timedelta(milliseconds=1)) is None
    soon = replace(ride, arrival_eta_s=1)
    assert arrival(soon, car, SAMPLE + timedelta(seconds=1)) is None


@pytest.mark.parametrize(
    'service, pickup', [('ONE_WAY', '승차'), ('CARGO', '수거'), ('RENT', '인수')]
)
def test_service_target_changes_after_handover(service, pickup) -> None:
    data = _data()
    data['requests'][0].update(serviceType=service, rentalRemainingS=120)
    snapshot = parse(data)
    ride, car = snapshot.requests[0], snapshot.vehicles[0]
    assert arrival(ride, car, SAMPLE)[0].startswith(f'{pickup} 예정')
    phase = 'IN_TRANSIT' if service == 'CARGO' else 'TO_DEST'
    driving = replace(
        ride, status='IN_PROGRESS', service_phase=phase, arrival_target='DESTINATION'
    )
    moving = replace(car, status='TO_DEST', reported_state='TO_DEST')
    text, _ = arrival(driving, moving, SAMPLE)
    assert text.startswith('도착 예정') and '(12초)' in text and '120' not in text
    assert arrival(driving, car, SAMPLE) is None


def test_malformed_or_absent_live_fields_never_use_the_assignment_estimate() -> None:
    for change in [
        *({'arrivalEtaS': value} for value in (None, True, 0, -1, 3.4, '12', 10**30)),
        {'arrivalReportedAt': None},
        {'arrivalReportedAt': 'bad'},
        {'arrivalReportedAt': '2026-12-11T07:04:56'},
        {'arrivalTarget': 'DEPOT'},
        {'arrivalTarget': 'DESTINATION'},
        {'servicePhase': 'WAIT_BOARDING'},
        {'dispatchId': None},
        {'vehicleNo': 'PINKY-02'},
        {'status': 'COMPLETED'},
        {'status': 'CANCELLED'},
        {'assignedAt': (SAMPLE + timedelta(seconds=1)).isoformat()},
    ]:
        data = _data()
        data['requests'][0].update(change)
        snapshot = parse(data)
        assert arrival(snapshot.requests[0], snapshot.vehicles[0], SAMPLE) is None, (
            change
        )


def test_stopped_disconnected_and_mismatched_reports_are_hidden() -> None:
    snapshot = parse(_data())
    ride, car = snapshot.requests[0], snapshot.vehicles[0]
    for change in [
        {'stop_reason': 'OBSTACLE'},
        {'speed_mps': 0},
        {'needs_operator': True},
        {'connection': 'DISCONNECTED'},
        {'reported_state': 'IDLE'},
        {'position_at': None},
        {'position_at': SAMPLE + timedelta(milliseconds=1)},
    ]:
        assert arrival(ride, replace(car, **change), SAMPLE) is None, change


def test_timer_expires_even_if_the_server_sends_nothing_else(qtbot) -> None:
    label = ArrivalLabel()
    qtbot.addWidget(label)
    now = datetime.now(UTC)
    snapshot = parse(_data(now - timedelta(seconds=2.85)))
    label.bind(snapshot.requests[0], snapshot.vehicles[0], now)
    assert '승차 예정' in label.text()
    qtbot.waitUntil(lambda: label.isHidden() and not label.text(), timeout=1200)


def test_dashboard_and_selected_vehicle_clear_eta_on_link_loss(qtbot) -> None:
    window = MainWindow(FakeApi(), load())
    qtbot.addWidget(window)
    snapshot = parse(_data(datetime.now(UTC)))
    window.api.snapshot.emit(snapshot)
    window.select(1)
    card = window.console.overview.cards[1]
    assert '승차 예정' in card.activity.text()
    assert window.vehicles.arrival.text() == card.activity.text()
    window.api.link.emit(False)
    assert '예정' not in card.activity.text()
    assert not window.vehicles.arrival.text()
