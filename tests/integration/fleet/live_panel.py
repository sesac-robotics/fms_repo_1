"""The Android trip stays visible while the operator explores cards or events."""

from datetime import UTC, datetime

from amo_admin.model import Request, Vehicle
from amo_admin.ui import labels, services
from amo_admin.ui.arrival import ArrivalLabel
from amo_admin.ui.window import MainWindow
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout


class RideBanner(QFrame):
    """Display the demo's single active ride independently of operator selection."""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(objectName='ride')
        window.account.hide()
        window.title.setText('AMoDE   /   모의 운행  2×')
        window.logout.setText('시연 종료')
        window.layer_boxes['lanes'].setChecked(False)
        self.setStyleSheet("""
            QFrame#ride { background: #163f60; border-radius: 10px; }
            QLabel { color: white; font-size: 17px; font-weight: 600; }
            QLabel#key { color: #bbdaef; font-size: 13px; font-weight: 400; }
            QLabel#route { font-size: 22px; }
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 13, 20, 13)
        layout.setSpacing(20)
        self.values: list[QLabel] = []
        self.arrival = ArrivalLabel()
        self.arrival.setText('—')
        for field, width in [
            ('서비스', 2),
            ('고객', 2),
            ('운행 구간', 4),
            ('운행 상태', 4),
            ('배정 차량', 3),
            ('예상 시각 · 남은 시간', 4),
        ]:
            column = QVBoxLayout()
            column.setSpacing(4)
            key = QLabel(field, objectName='key')
            value = self.arrival if field == '예상 시각 · 남은 시간' else QLabel('—')
            value.setTextFormat(Qt.TextFormat.PlainText)
            self.values.append(value)
            column.addWidget(key)
            column.addWidget(value)
            layout.addLayout(column, width)
            if field == '운행 구간':
                value.setObjectName('route')
        window.console.content.insertWidget(1, self)

    def display(self, ride: Request, car: Vehicle | None) -> None:
        """Keep customer arrival and rental time separate for the current assignment."""
        customer = ride.passenger_name or f'호출 #{ride.id}'
        self.values[1].setToolTip(f'Android · 호출 #{ride.id}')
        route = labels.route(ride)
        status = services.phase(ride)
        number = '—'
        self.arrival.bind(ride, car, datetime.now(UTC), '—')
        if car:
            number = car.number
            status = services.activity(car, ride)
            if ride.service_type == 'RENT' and ride.rental_remaining_s is not None:
                status += f' · 대여 {max(0, round(ride.rental_remaining_s))}초 남음'
            if car.stopped:
                status = '정지'
        for label, value in zip(
            self.values[:-1],
            (services.name(ride), customer, route, status, number),
            strict=True,
        ):
            label.setText(value)
