"""Vehicle list and the operator buttons for the selected vehicle.

Buttons are enabled from the snapshot as a hint only; the server checks every
command again and its refusal is shown as it is. Recall and switching dispatch
off ask for confirmation first.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from amo_admin.model import Snapshot, Vehicle
from amo_admin.ui import inspection, labels, services
from amo_admin.ui.arrival import ArrivalLabel
from amo_admin.ui.vehicle_tabs import VehicleTabs


def ask(parent: QWidget, title: str, text: str) -> bool:
    answer = QMessageBox.question(parent, title, text)
    return answer == QMessageBox.StandardButton.Yes


class VehiclePanel(QWidget):
    selected = pyqtSignal(int)
    action = pyqtSignal(str, int, dict)  # action, vehicle id, body

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.confirm: Callable[[QWidget, str, str], bool] = ask
        self.vehicle: Vehicle | None = None
        self.views = VehicleTabs()
        self.views.selected.connect(self.selected)
        self.table = self.views.table
        self.back = QPushButton('←  돌아가기')
        self.readout = QLabel('차량 관리', objectName='vehicleNumber')
        self.trip = QLabel()
        self.arrival = ArrivalLabel()
        self.arrival.setStyleSheet('color: #175a97; font-weight: 600;')
        self.arrival.hide()
        self.notice = QLabel()
        self.detail = QLabel('차량을 고르세요', objectName='muted')
        for label in (self.readout, self.trip, self.notice, self.detail):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
        self.trip.hide()
        self.notice.hide()
        self.buttons = {
            'stop': QPushButton('정지'),
            'resume': QPushButton('재개'),
            'restart-approval': QPushButton('재출발 승인'),
            'recall': QPushButton('회수'),
            'dispatch-enabled': QPushButton('배차 끄기'),
        }
        self.buttons['stop'].setObjectName('danger')
        self.controls = QWidget()
        row = QHBoxLayout(self.controls)
        row.setContentsMargins(0, 0, 0, 0)
        for name, button in self.buttons.items():
            button.clicked.connect(lambda _=False, n=name: self._press(n))
            row.addWidget(button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 3, 0, 0)
        layout.setSpacing(6)
        header = QHBoxLayout()
        header.addWidget(self.back)
        header.addWidget(self.readout, 1)
        header.addWidget(self.detail)
        layout.addLayout(header)
        layout.addWidget(self.trip)
        layout.addWidget(self.arrival)
        layout.addWidget(self.notice)
        layout.addWidget(self.views, 1)
        layout.addWidget(self.controls)

    def show_snapshot(
        self, snapshot: Snapshot, selected: int | None, now: datetime
    ) -> None:
        """Bind the inspector to a single car without invoking any operator action."""
        car = snapshot.vehicle(selected) if selected is not None else None
        self.vehicle = car
        ride = inspection.current_ride(snapshot, car) if car else None
        self.arrival.bind(ride, car, now)
        self.views.refresh(snapshot, car, ride, now)
        self._update_buttons()
        self.trip.setVisible(ride is not None)
        if ride:
            passenger = ride.passenger_name or f'호출 #{ride.id}'
            self.trip.setText(
                f'{services.name(ride)}  ·  {passenger}  ·  {labels.route(ride)}'
            )
            self.trip.setToolTip(f'호출 #{ride.id}')
        else:
            self.trip.clear()
            self.trip.setToolTip('')
        if car is None:
            self.readout.setText('차량 관리')
            self.detail.setText('차량을 고르세요')
            self.notice.clear()
            self.notice.hide()
            return
        self.readout.setText(f'{car.number}  ·  {services.activity(car, ride)}')
        connected = labels.CONNECTIONS.get(car.connection, car.connection)
        battery = '—' if car.battery_percent is None else f'{car.battery_percent:.0f}%'
        self.detail.setText(f'{connected}  ·  배터리 {battery}')
        issue = inspection.warning(car)
        bay = inspection.bay_summary(car.bay) if car.bay else ''
        self.notice.setText(issue or bay)
        self.notice.setVisible(bool(issue or bay))
        color = '#a12a20' if issue else '#175a97'
        if self.notice.property('accent') != color:
            self.notice.setProperty('accent', color)
            self.notice.setStyleSheet(f'color: {color}; font-weight: 600;')

    def _update_buttons(self) -> None:
        v = self.vehicle
        self.controls.setVisible(v is not None)
        if v is None:
            for button in self.buttons.values():
                button.setEnabled(False)
            return
        self.buttons['dispatch-enabled'].setEnabled(True)
        connected = v.connection == 'CONNECTED'
        self.buttons['stop'].setEnabled(connected)
        self.buttons['resume'].setEnabled(v.stopped and not v.needs_operator)
        self.buttons['restart-approval'].setEnabled(v.needs_operator and connected)
        self.buttons['recall'].setEnabled(v.dispatch_enabled)
        toggle = '배차 끄기' if v.dispatch_enabled else '배차 켜기'
        self.buttons['dispatch-enabled'].setText(toggle)

    def _press(self, name: str) -> None:
        v = self.vehicle
        if v is None:
            return
        body: dict = {}
        if name == 'recall' and not self.confirm(
            self, '회수', f'{v.number}를 배차에서 빼고 차고로 보냅니다. 계속할까요?'
        ):
            return
        if name == 'dispatch-enabled':
            body = {'enabled': not v.dispatch_enabled}
            if v.dispatch_enabled and not self.confirm(
                self, '배차 끄기', f'{v.number}에 새 호출을 주지 않습니다. 계속할까요?'
            ):
                return
        self.action.emit(name, v.id, body)
