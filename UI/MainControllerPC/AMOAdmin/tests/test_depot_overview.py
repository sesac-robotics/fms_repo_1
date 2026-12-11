"""The fleet overview must distinguish services and use observed charging evidence."""

from copy import deepcopy
from datetime import UTC, datetime

from samples import SNAPSHOT
from test_window import FakeApi

from amo_admin.model import parse
from amo_admin.road_map import load
from amo_admin.ui.window import MainWindow


def test_services_and_depot_evidence(qtbot) -> None:
    """Only active assignments count. A charging bay is separate from the vehicle state."""
    win = MainWindow(FakeApi(), load())
    qtbot.addWidget(win)
    data = deepcopy(SNAPSHOT)
    data['requests'] = [
        dict(data['requests'][0], id=i, vehicleNo=f'PINKY-{i:02d}', serviceType=kind)
        for i, kind in enumerate(('ONE_WAY', 'RENT', 'CARGO'), 1)
    ]
    data['requests'].append(
        dict(data['requests'][0], id=7, vehicleNo='PINKY-04', status='COMPLETED')
    )
    data['vehicles'][3].update(
        status='CHARGING',
        connection='CONNECTED',
        lastReportAt=datetime.now(UTC).isoformat(),
        bay={'place': 'C4', 'purpose': 'CHARGE', 'status': 'CHARGING'},
        unavailableReason='PAUSED',
    )
    win.api.snapshot.emit(parse(data))
    summary = win.console.overview.services.text()
    for label in ('택시 1대', '렌터카 1대', '화물 1대'):
        assert label in summary
    card = win.console.overview.cards[4]
    assert '충전 중' in card.status.text() and 'C4' in card.activity.text()
    card.click()
    assert win.selected == 4 and not win.api.sent
    assert win.vehicles.views.assignment.item(1, 1).text() == '충전 칸 해제 대기'
    data['vehicles'][3]['bay']['status'] = 'ENDED'
    win.api.snapshot.emit(parse(data))
    assert '충전 종료' in card.status.text() and '충전 중' not in card.status.text()
