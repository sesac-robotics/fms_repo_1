"""Exercise actual hit testing, feed ordering and overflow with synthetic records."""

from copy import deepcopy

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QGraphicsEllipseItem
from samples import SNAPSHOT
from test_window import FakeApi

from amo_admin.model import parse
from amo_admin.road_map import load
from amo_admin.ui.tables import REQUEST_ID
from amo_admin.ui.window import MainWindow


@pytest.fixture
def dashboard(qtbot):
    """Show a real desktop window on the offscreen display with no live connection."""
    win = MainWindow(FakeApi(), load())
    qtbot.addWidget(win)
    win.resize(1339, 950)
    win.show()
    return win


def _fleet(count: int) -> dict:
    data = deepcopy(SNAPSHOT)
    data['vehicles'] = [
        dict(
            data['vehicles'][0],
            id=i,
            vehicleNo=f'PINKY-{i:02}',
            xM=(i - 1) % 4 * 0.4 + 0.35,
            yM=(i - 1) // 4 * 0.4 + 0.35,
        )
        for i in range(1, count + 1)
    ]
    data['requests'][0].update(passengerName='김민지', vehicleNo=f'PINKY-{count:02}')
    return data


@pytest.mark.parametrize('page', ['home', 'map'])
def test_map_click_opens_only_the_assigned_trip(dashboard, page, qtbot) -> None:
    win = dashboard
    data = _fleet(8)
    win.api.snapshot.emit(parse(data))
    win.console.tabs[page].click()
    qtbot.waitUntil(lambda: win.map.viewport().isVisible())
    point = win.map.to_scene(1.55, 0.75)
    qtbot.mouseClick(
        win.map.viewport(), Qt.MouseButton.LeftButton, pos=win.map.mapFromScene(point)
    )
    assert win.selected == 8 and win.vehicles.vehicle.number == 'PINKY-08'
    assert win.vehicles.trip.isVisible()
    assert (
        '김민지' in win.vehicles.trip.text()
        and '역·상가 → 병원' in win.vehicles.trip.text()
    )
    assert '배터리' in win.vehicles.detail.text()
    data['requests'][0].update(status='COMPLETED')
    win.api.snapshot.emit(parse(data))
    assert win.vehicles.trip.isHidden()
    win.vehicles.back.click()
    assert win.console.page == page and win.selected is None and not win.api.sent


def test_log_order_context_and_legacy_fallback(dashboard) -> None:
    win = dashboard
    data = _fleet(4)
    later = dict(data['events'][0], id=12, requestId=7, vehicle='PINKY-04')
    missing_time = dict(later, id=13, time=None, requestId=None)
    data['events'] = [missing_time, *reversed(data['events']), later]
    win.api.snapshot.emit(parse(data))
    log = win.history.events
    assert win.console.panel.widget(0) is win.history
    assert win.history.currentWidget() is log
    assert [log.item(i, 1).text() for i in range(4)] == [
        'PINKY-04',
        'PINKY-02',
        'PINKY-01',
        'PINKY-04',
    ]
    assert log.item(0, 3).text() == '김민지 · 역·상가 → 병원'
    assert '김민지' not in log.item(3, 3).text()
    cell = win.history.requests.item(0, 0)
    assert cell.text() == '김민지' and cell.data(REQUEST_ID) == 7
    win.history.requests.itemClicked.emit(cell)
    assert win.selected == 4 and not win.api.sent
    win.api.snapshot.emit(parse(SNAPSHOT))
    assert win.history.requests.item(0, 0).text() == '호출 #7'
    assert win.history.requests.item(0, 1).text() == '역·상가 → 병원'
    assert win.vehicles.trip.isHidden()


def test_overflow_scrolls_to_last_car_and_updates_membership(dashboard, qtbot) -> None:
    win = dashboard
    overview = win.console.overview
    win.resize(1120, 720)
    win.api.snapshot.emit(parse(_fleet(12)))
    assert len(overview.cards) == win.vehicles.table.rowCount() == 12
    markers = {
        i.data(0)
        for i in win.map.scene().items()
        if isinstance(i, QGraphicsEllipseItem)
    }
    assert markers.issuperset(overview.cards)
    bar = overview.area.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0)
    card = overview.cards[12]
    overview.area.ensureWidgetVisible(card)
    qtbot.waitUntil(lambda: not card.visibleRegion().isEmpty())
    qtbot.mouseClick(card, Qt.MouseButton.LeftButton)
    assert win.selected == 12 and not win.api.sent
    win.api.snapshot.emit(parse(_fleet(4)))
    assert len(overview.cards) == 4 and win.vehicles.vehicle is None
    assert all(not button.isEnabled() for button in win.vehicles.buttons.values())


@pytest.mark.parametrize(
    ('service', 'phase', 'expected', 'kind'),
    [
        ('RENT', 'TO_DEST', '대여 중', '렌터카'),
        ('CARGO', 'WAIT_HANDOFF', '화물 수거 대기', '화물'),
        ('CARGO', 'TO_DECOUPLE', '하차장 이동', '화물'),
        ('CARGO', 'DECOUPLE_WAIT', '카트 분리 대기', '화물'),
    ],
)
def test_service_progress_on_map_card_and_details(
    dashboard, service, phase, expected, kind
) -> None:
    """One IF-03 assignment supplies the map, the summary and the selected car."""
    data = _fleet(4)
    data['requests'][0].update(
        serviceType=service,
        servicePhase=phase,
        status='IN_PROGRESS',
        rentalDurationS=60,
        rentalRemainingS=42,
    )
    dashboard.api.snapshot.emit(parse(data))
    card = dashboard.console.overview.cards[4]
    assert expected in card.status.text()
    assert any(expected in i.toolTip() for i in dashboard.map.scene().items())
    assert dashboard.history.requests.item(0, 3).text() == expected
    assert dashboard.history.requests.item(0, 4).text() == kind
    card.click()
    assert expected in dashboard.vehicles.readout.text()
    table = dashboard.vehicles.views.assignment
    info = {
        table.item(i, 0).text(): table.item(i, 1).text()
        for i in range(table.rowCount())
    }
    assert expected in info['서비스']
    assert info.get('남은 시간') == ('42초' if service == 'RENT' else None)
    assert not dashboard.api.sent
