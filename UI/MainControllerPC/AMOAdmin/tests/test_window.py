"""The main window draws a snapshot and turns clicks into commands."""

import copy
from datetime import UTC, datetime, timedelta

import pytest
from PyQt6.QtCore import QObject, pyqtSignal
from samples import SNAPSHOT

from amo_admin import model
from amo_admin.road_map import load
from amo_admin.ui.window import MainWindow

ROAD = load()


class FakeApi(QObject):
    snapshot = pyqtSignal(object)
    link = pyqtSignal(bool)
    command_done = pyqtSignal(str, int, int, str)
    signed_in = pyqtSignal(dict)

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[tuple] = []

    def command(self, action, vehicle_id, **body) -> None:
        self.sent.append((action, vehicle_id, body))

    def sign_out(self) -> None:
        pass


@pytest.fixture
def window(qtbot):
    api = FakeApi()
    win = MainWindow(api, ROAD)
    qtbot.addWidget(win)
    win.show()
    document, now = copy.deepcopy(SNAPSHOT), datetime.now(UTC)
    for vehicle, age in zip(document['vehicles'], (0, 1, 25), strict=False):
        when = now - timedelta(seconds=age)
        vehicle['lastReportAt'] = when.isoformat().replace('+00:00', 'Z')
    api.snapshot.emit(model.parse(document, now))
    return win, api


def vehicle_items(win):
    return [i for i in win.map.scene().items() if i.data(0) is not None]


def test_snapshot_is_drawn_everywhere(window) -> None:
    win, _ = window
    ids = {i.data(0) for i in vehicle_items(win)}
    assert ids == {1, 2, 3}  # PINKY-04 has no position yet.
    assert win.alerts.heading.text() == '확인이 필요한 차량 (2)'
    assert win.vehicles.table.rowCount() == 4
    assert win.vehicles.table.item(2, 5).text() == '배차 꺼짐'
    assert win.history.commands.item(1, 4).text() == '실패 (NO_ACK)'
    assert win.history.requests.item(0, 3).text() == '배차됨'
    assert win.alerts.events.count() == 1  # Only warnings, not DEPARTED.


def test_old_positions_are_marked(window) -> None:
    win, _ = window
    texts = [i.toPlainText() for i in win.map.scene().items()
             if hasattr(i, 'toPlainText')]  # fmt: skip
    assert 'PINKY-03\n대기 · 25초 전' in texts  # Silent for 25 s.
    assert 'PINKY-01\n승차지 이동' in texts  # Current: no age shown.


def test_buttons_follow_the_selected_vehicle(window) -> None:
    win, api = window
    win.select(2)  # Emergency stop, waiting for approval.
    buttons = win.vehicles.buttons
    assert buttons['restart-approval'].isEnabled()
    assert not buttons['resume'].isEnabled()
    buttons['restart-approval'].click()
    assert api.sent == [('restart-approval', 2, {})]
    win.select(3)  # Disconnected and out of dispatch.
    assert (
        not buttons['stop'].isEnabled() and not buttons['restart-approval'].isEnabled()
    )
    assert buttons['dispatch-enabled'].text() == '배차 켜기'
    buttons['dispatch-enabled'].click()
    assert api.sent[-1] == ('dispatch-enabled', 3, {'enabled': True})


def test_recall_asks_first(window) -> None:
    win, api = window
    win.select(1)
    win.vehicles.confirm = lambda *_: False
    win.vehicles.buttons['recall'].click()
    assert api.sent == []
    win.vehicles.confirm = lambda *_: True
    win.vehicles.buttons['recall'].click()
    assert api.sent == [('recall', 1, {})]


def test_alert_card_approves_directly(window, qtbot) -> None:
    win, api = window
    from PyQt6.QtWidgets import QPushButton

    approve = [
        b for b in win.alerts.findChildren(QPushButton) if b.text() == '재출발 승인'
    ]
    assert len(approve) == 1  # PINKY-03 is disconnected: no approval offered.
    approve[0].click()
    assert api.sent == [('restart-approval', 2, {})]


def test_refusal_is_explained(window) -> None:
    win, api = window
    api.command_done.emit('recall', 2, 409, 'PASSENGER_ON_BOARD')
    assert '승객이 타고 있어' in win.notice.text()
    api.link.emit(False)
    assert '서버 응답 없음' in win.link_label.text()


def test_layer_boxes_toggle_the_map(window) -> None:
    win, _ = window
    win.layer_boxes['lanes'].setChecked(False)
    assert not win.map.layers['lanes'].isVisible()
    win.layer_boxes['lanes'].setChecked(True)
    assert win.map.layers['lanes'].isVisible()


def test_vehicles_are_redrawn_without_touching_the_map(window) -> None:
    win, api = window
    before = len(win.map.scene().items())
    api.snapshot.emit(win.snapshot)
    assert len(win.map.scene().items()) == before


def test_overview_opens_a_live_vehicle_and_returns_without_commands(window) -> None:
    win, api = window
    console = win.console
    card = console.overview.cards[1]
    api.snapshot.emit(win.snapshot)
    assert console.overview.cards[1] is card
    card.click()
    assert win.selected == 1 and console.inspector.currentWidget() is win.vehicles
    assert 'PINKY-01' in win.vehicles.readout.text()
    win.vehicles.back.click()
    assert console.page == 'home' and win.selected is None
    assert not api.sent


def test_event_selection_uses_the_reported_vehicle_and_preserves_context(
    window,
) -> None:
    win, api = window
    console = win.console
    assert '2' in console.tabs['events'].text()
    console.tabs['events'].click()
    assert win.history.currentWidget() is win.history.events
    win.history.events.itemClicked.emit(win.history.events.item(0, 2))
    assert win.selected == 2
    win.vehicles.back.click()
    assert console.page == 'events'
    assert not api.sent


def test_map_and_settings_keep_the_feed_and_alerts_visible(window) -> None:
    win, api = window
    console = win.console
    console.tabs['map'].click()
    assert console.panel.isHidden()
    console.settings.click()
    win.layer_boxes['lanes'].setChecked(False)
    api.snapshot.emit(win.snapshot)
    win.map.vehicle_clicked.emit(1)
    assert console.page == 'fleet' and not console.panel.isHidden()
    win.vehicles.back.click()
    assert console.page == 'map' and not win.map.layers['lanes'].isVisible()
    assert not api.sent


def test_reconnecting_blocks_commands_and_keeps_the_last_snapshot(window) -> None:
    win, api = window
    win.select(1)
    api.link.emit(False)
    assert not win.console.offline.isHidden()
    win.vehicles.buttons['stop'].click()
    assert not api.sent and win.snapshot.vehicle(1).number == 'PINKY-01'
    api.link.emit(True)
    assert win.console.offline.isHidden() and win.vehicles.buttons['stop'].isEnabled()
    assert not api.sent
