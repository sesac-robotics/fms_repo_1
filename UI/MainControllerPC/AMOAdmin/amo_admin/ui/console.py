"""FMS navigation keeps one live map, one history and one signed-in session."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from amo_admin.ui.map_layers import LAYERS
from amo_admin.ui.overview import Overview

if TYPE_CHECKING:
    from amo_admin.ui.window import MainWindow


class Console(QWidget):
    """Switch the inspector without creating a second view of the network feed."""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(objectName='console')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.window = window
        self.overview = Overview()
        self.overview.selected.connect(window.select)
        self.inspector = QStackedWidget()
        self.inspector.addWidget(self.overview)
        self.inspector.addWidget(window.vehicles)
        self.incidents = QScrollArea()
        self.incidents.setWidgetResizable(True)
        self.incidents.setWidget(window.alerts)
        self.inspector.addWidget(self.incidents)
        self.panel = QSplitter(Qt.Orientation.Vertical)
        self.panel.addWidget(window.history)
        self.panel.addWidget(self.inspector)
        self.panel.setChildrenCollapsible(False)
        self.panel.setSizes([345, 300])
        self.panel.setMinimumWidth(425)
        self.panel.setMaximumWidth(540)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self._map_box(), 3)
        body.addWidget(self.panel, 2)
        header = QHBoxLayout()
        header.addWidget(window.title)
        header.addSpacing(18)
        header.addWidget(self.overview.services)
        header.addStretch()
        header.addWidget(window.account)
        header.addWidget(window.logout)
        self.content = QVBoxLayout()
        self.content.setContentsMargins(18, 14, 18, 15)
        self.content.setSpacing(12)
        self.content.addLayout(header)
        self.offline = QLabel(
            '연결이 끊겨 마지막 수신 화면을 표시합니다. 자동으로 다시 연결합니다.',
            objectName='offline',
        )
        self.offline.hide()
        self.content.addWidget(self.offline)
        window.notice.hide()
        self.content.addWidget(window.notice)
        self.content.addLayout(body, 1)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._sidebar())
        layout.addLayout(self.content, 1)
        self.page = 'home'
        self.previous = 'home'
        self.navigate('home')

    def _sidebar(self) -> QWidget:
        rail = QFrame(objectName='rail')
        rail.setFixedWidth(114)
        layout = QVBoxLayout(rail)
        layout.setContentsMargins(10, 22, 10, 18)
        layout.setSpacing(9)
        layout.addWidget(
            QLabel('AMO', objectName='brand'), alignment=Qt.AlignmentFlag.AlignCenter
        )
        layout.addSpacing(18)
        self.tabs: dict[str, QPushButton] = {}
        group = QButtonGroup(rail)
        for key, label in [
            ('home', '홈'),
            ('map', '전체 지도'),
            ('fleet', '차량 관리'),
            ('events', '이벤트'),
        ]:
            tab = QPushButton(label, checkable=True)
            group.addButton(tab)
            tab.clicked.connect(lambda _, k=key: self.navigate(k))
            layout.addWidget(tab)
            self.tabs[key] = tab
        layout.addStretch()
        self.connection = QLabel('연결 중', objectName='connection')
        layout.addWidget(self.connection, alignment=Qt.AlignmentFlag.AlignCenter)
        self.window.link_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.window.link_label.setWordWrap(True)
        self.window.link_label.setMaximumWidth(92)
        layout.addWidget(self.window.link_label)
        layout.addSpacing(10)
        self.settings = QPushButton('지도 설정', checkable=True)
        self.settings.toggled.connect(self.layers.setVisible)
        layout.addWidget(self.settings)
        return rail

    def _map_box(self) -> QWidget:
        w = self.window
        box = QFrame(objectName='mapBox')
        layout = QVBoxLayout(box)
        heading = QHBoxLayout()
        heading.addWidget(QLabel('운행 지도', objectName='sectionTitle'))
        heading.addStretch()
        heading.addWidget(
            QLabel(f'{w.map.road.map_id}  /  v{w.map.road.version}', objectName='muted')
        )
        layout.addLayout(heading)
        self.layers = QWidget()
        grid = QGridLayout(self.layers)
        for index, (key, (label, _)) in enumerate(LAYERS.items()):
            toggle = QCheckBox(label, checked=w.map.layers[key].isVisible())
            toggle.toggled.connect(lambda on, k=key: w.map.set_layer(k, on))
            w.layer_boxes[key] = toggle
            grid.addWidget(toggle, index // 3, index % 3)
        self.layers.hide()
        layout.addWidget(self.layers)
        layout.addWidget(w.map, 1)
        layout.addWidget(w.signals)
        return box

    def navigate(self, page: str) -> None:
        """Keep the live feed running while switching views or returning home."""
        w = self.window
        if page == 'fleet' and self.page != 'fleet':
            self.previous = self.page
            self._standard_sizes = self.panel.sizes()
            self.panel.setSizes([220, 460])
        elif self.page == 'fleet' and page != 'fleet':
            self.panel.setSizes(self._standard_sizes)
        self.page = page
        self.tabs[page].setChecked(True)
        self.panel.setVisible(page != 'map')
        if page != 'fleet':
            w.selected = None
            w.vehicles.show_snapshot(w.snapshot, None, datetime.now(UTC))
            w.map.show_snapshot(w.snapshot, None, datetime.now(UTC))
        if page == 'events':
            self.inspector.setCurrentWidget(self.incidents)
            w.history.setCurrentWidget(w.history.events)
        elif page == 'fleet':
            self.inspector.setCurrentWidget(w.vehicles)
        else:
            self.inspector.setCurrentWidget(self.overview)
            if page == 'home':
                w.history.setCurrentWidget(w.history.events)

    def show_link(self, online: bool) -> None:
        """Keep navigation usable during a loss of contact, disabling operator inputs."""
        self.connection.setText('●  연결됨' if online else '●  연결 끊김')
        self.connection.setStyleSheet(
            'color: #76e1bf;' if online else 'color: #ffb8af;'
        )
        self.offline.setVisible(not online)
        self.window.vehicles.controls.setEnabled(online)
        self.window.alerts.setEnabled(online)

    def alert_count(self, count: int) -> None:
        """Count current vehicles needing attention, independent of log pagination."""
        tab = self.tabs['events']
        title = f'이벤트   {count}' if count else '이벤트'
        if tab.text() == title:
            return
        tab.setText(title)
        tab.setStyleSheet('color: #ffc1b8; font-weight: 700' if count else '')
