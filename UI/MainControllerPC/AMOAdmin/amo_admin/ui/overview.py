"""Clickable vehicle summaries. The latest IF-03 snapshot owns the values."""

from collections import Counter
from datetime import datetime

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from amo_admin.model import Request, Snapshot, Vehicle
from amo_admin.ui import inspection, labels, services
from amo_admin.ui.arrival import ArrivalLabel
from amo_admin.ui.style import STALE_S, vehicle_color


class VehicleCard(QPushButton):
    """A keyboard-accessible detail shortcut with a stable vehicle identity."""

    def __init__(self, number: str, compact: bool) -> None:
        super().__init__()
        self.setObjectName('vehicleCard')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(68 if compact else 101)
        self.compact = compact
        self.number = QLabel(number, objectName='vehicleNumber')
        self.number.setTextFormat(Qt.TextFormat.PlainText)
        self.battery = QLabel(objectName='muted')
        self.status = QLabel()
        self.activity = ArrivalLabel()
        self.activity.setObjectName('muted')
        self.activity.setVisible(not compact)
        top = QHBoxLayout()
        top.addWidget(self.number)
        top.addStretch()
        top.addWidget(self.battery)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 7, 12, 7)
        layout.setSpacing(5)
        layout.addLayout(top)
        layout.addWidget(self.status)
        layout.addWidget(self.activity)
        for child in self.findChildren(QLabel):
            child.setTextFormat(Qt.TextFormat.PlainText)
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def refresh(self, car: Vehicle, now: datetime, ride: Request | None = None) -> None:
        """Show stale data explicitly instead of reporting it as current motion."""
        age = car.age_s(now)
        stale = age is None or age > STALE_S
        battery = '—' if car.battery_percent is None else f'{car.battery_percent:.0f}%'
        state = services.activity(car, ride)
        if car.bay and car.bay.status in ('CHARGING', 'ENDED', 'FAULT'):
            state = inspection.BAY_STATES[car.bay.status]
        if car.connection != 'CONNECTED':
            state = labels.CONNECTIONS.get(car.connection, car.connection)
        elif car.needs_operator:
            state = '운영자 확인 필요'
        elif car.stopped:
            state = '정지 · ' + labels.STOP_REASONS.get(
                car.stop_reason, car.stop_reason
            )
        activity = '배차 켜짐' if car.dispatch_enabled else '배차 꺼짐'
        if stale or car.connection != 'CONNECTED':
            activity = f'마지막 보고  {labels.age(age)}'
        elif car.bay:
            purpose = '충전' if car.bay.purpose == 'CHARGE' else '주차'
            suffix = ' 예약' if car.bay.status == 'RESERVED' else ''
            activity = f'{purpose} 칸 {car.bay.place}{suffix}'
        elif car.speed_mps is not None and car.status != 'IDLE':
            activity = (
                f'{services.name(ride)}  ·  ' if ride else ''
            ) + f'{car.speed_mps:.2f} m/s'
        elif car.unavailable_reason:
            activity = labels.unavailable(car.unavailable_reason)
        color = vehicle_color(car).name()
        if self.property('accent') != color:
            self.setProperty('accent', color)
            self.status.setStyleSheet(f'color: {color}; font-weight: 600;')
        self.number.setText(car.number)
        summary = state
        if self.compact and (stale or car.connection != 'CONNECTED'):
            summary += f' · {labels.age(age)}'
        self.status.setText('●  ' + summary)
        self.battery.setText(f'배터리 {battery}')
        self.activity.bind(ride, car, now, '' if self.compact else activity)
        self.setAccessibleName(f'{car.number}, {state}, {battery}, {activity}')


class Overview(QWidget):
    """Keep the same buttons while positions change, including during a click."""

    selected = pyqtSignal(int)

    def __init__(self) -> None:
        super().__init__()
        self.cards: dict[int, VehicleCard] = {}
        self.count = QLabel(objectName='muted')
        self.services = QLabel(objectName='muted')
        top = QHBoxLayout()
        top.addWidget(QLabel('차량 현황', objectName='sectionTitle'))
        top.addStretch()
        top.addWidget(self.count)
        holder = QWidget()
        self.grid = QGridLayout(holder)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(8)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setWidget(holder)
        self.area.setMinimumHeight(120)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.area)

    def refresh(self, snapshot: Snapshot, now: datetime) -> None:
        """Rebuild the grid only when the fleet membership or ordering changes."""
        active = {
            r.vehicle_no: r
            for r in snapshot.requests
            if r.vehicle_no and r.status in {'ASSIGNED', 'IN_PROGRESS'}
        }
        counts = Counter(ride.service_type for ride in active.values())
        summary = [f'{name} {counts[k]}대' for k, name in services.NAMES.items()]
        unknown = sum(n for k, n in counts.items() if k not in services.NAMES)
        if unknown:
            summary.append(f'기타 {unknown}대')
        self.services.setText('현재 배차     ' + '   ·   '.join(summary))
        ids = [v.id for v in snapshot.vehicles]
        if ids != list(self.cards):
            for button in self.cards.values():
                self.grid.removeWidget(button)
                button.hide()
                button.deleteLater()
            self.cards.clear()
            for i, car in enumerate(snapshot.vehicles):
                card = VehicleCard(car.number, compact=len(ids) > 4)
                card.clicked.connect(lambda _, key=car.id: self.selected.emit(key))
                self.grid.addWidget(card, i // 2, i % 2)
                self.cards[car.id] = card
        online = sum(v.connection == 'CONNECTED' for v in snapshot.vehicles)
        self.count.setText(f'전체 {len(ids)}대  ·  연결 {online}대')
        for car in snapshot.vehicles:
            ride = active.get(car.number)
            self.cards[car.id].refresh(car, now, ride)
