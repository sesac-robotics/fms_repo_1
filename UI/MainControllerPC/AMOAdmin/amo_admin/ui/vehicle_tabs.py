"""Read-only inspection tables that retain the selected page and scroll position."""

from datetime import datetime
from html import escape

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
)

from amo_admin.model import Request, Snapshot, Vehicle
from amo_admin.ui import inspection, labels

COLUMNS = ('차량', '상태', '연결', '배터리', '배차', '새 호출 불가 사유')


class Facts(QTableWidget):
    """A labelled value list. Keep unchanged rows intact during telemetry polls."""

    def __init__(self) -> None:
        super().__init__(0, 2)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.verticalHeader().hide()
        self.horizontalHeader().hide()
        self.setColumnWidth(0, 110)
        self.horizontalHeader().setStretchLastSection(True)
        self.verticalHeader().setMinimumSectionSize(30)
        self.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

    def update_rows(self, rows: inspection.Rows) -> None:
        """Update only values that changed, including explicit missing values."""
        if len(rows) != self.rowCount():
            self.setRowCount(len(rows))
        for row, values in enumerate(rows):
            for col, text in enumerate(values):
                item = self.item(row, col)
                if item is None:
                    item = QTableWidgetItem()
                    if col == 0:
                        item.setForeground(QColor('#506780'))
                    self.setItem(row, col, item)
                if item.text() != text:
                    item.setText(text)
                    item.setToolTip(escape(text))


class VehicleTabs(QTabWidget):
    """Inspect one car or choose another from the live fleet."""

    selected = pyqtSignal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName('vehicleViews')
        self.telemetry = Facts()
        self.assignment = Facts()
        self.history = Facts()
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.cellClicked.connect(self._row_clicked)
        self.table.cellActivated.connect(self._row_clicked)
        self.addTab(self.telemetry, '차량 상태')
        self.addTab(self.assignment, '배차 · 차고')
        self.addTab(self.history, '운행 기록')
        self.addTab(self.table, '전체 차량')
        self._vehicle_id = None
        self._fleet = None
        self._records = None
        self.setCurrentWidget(self.table)
        self.tabBar().hide()

    def _row_clicked(self, row: int, _column: int) -> None:
        item = self.table.item(row, 0)
        if item is not None:
            self.setCurrentWidget(self.telemetry)
            self.selected.emit(int(item.data(Qt.ItemDataRole.UserRole)))

    def refresh(
        self,
        snapshot: Snapshot,
        car: Vehicle | None,
        ride: Request | None,
        now: datetime,
    ) -> None:
        """Clear prior data when the selected car disappears or changes."""
        vehicle_id = car.id if car else None
        if vehicle_id != self._vehicle_id:
            self._vehicle_id = vehicle_id
            self.tabBar().setVisible(car is not None)
            self.setCurrentWidget(self.telemetry if car else self.table)
            for facts in (self.telemetry, self.assignment, self.history):
                facts.scrollToTop()
                facts.update_rows([])
            self._records = None
        self._update_fleet(snapshot)
        if car is None:
            return
        self.telemetry.update_rows(inspection.telemetry(car, now))
        self.assignment.update_rows(inspection.assignment(car, ride))
        records = car.number, snapshot.events, snapshot.commands
        if records != self._records:
            self._records = records
            self.history.update_rows(inspection.history(snapshot, car.number))

    def _update_fleet(self, snapshot: Snapshot) -> None:
        rows = []
        for v in snapshot.vehicles:
            battery = '—' if v.battery_percent is None else f'{v.battery_percent:.0f}%'
            cells = (
                v.number,
                labels.state(v.status),
                labels.CONNECTIONS.get(v.connection, v.connection),
                battery,
                '켜짐' if v.dispatch_enabled else '꺼짐',
                labels.unavailable(v.unavailable_reason),
            )
            rows.append((v.id, cells))
        if self._fleet == (self._vehicle_id, rows):
            return
        self._fleet = self._vehicle_id, rows
        self.table.clearSelection()
        self.table.setRowCount(len(rows))
        for row, (vehicle_id, cells) in enumerate(rows):
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, vehicle_id)
                self.table.setItem(row, col, item)
            if vehicle_id == self._vehicle_id:
                self.table.selectRow(row)
        self.table.resizeColumnsToContents()
