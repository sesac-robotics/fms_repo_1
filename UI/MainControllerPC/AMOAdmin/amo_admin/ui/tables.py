"""Newest-first operations log and staff-only request and command details."""

from __future__ import annotations

from datetime import UTC, datetime
from html import escape

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
)

from amo_admin.model import Event, Request, Snapshot
from amo_admin.ui import labels, services

REQUEST_ID = Qt.ItemDataRole.UserRole + 1


def _table(headers: tuple[str, ...], widths: tuple[int, ...]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.verticalHeader().setDefaultSectionSize(36)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    for column, width in enumerate(widths):
        table.setColumnWidth(column, width)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _row(
    table: QTableWidget,
    row: int,
    cells: tuple[str, ...],
    vehicle_id: int | None,
    hint: str,
    request_id: int | None = None,
) -> None:
    for column, text in enumerate(cells):
        item = QTableWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, vehicle_id)
        item.setData(REQUEST_ID, request_id)
        action = ' · 차량 정보 열기' if vehicle_id is not None else ''
        item.setToolTip(escape(f'{text} · {hint}{action}'))
        table.setItem(row, column, item)


def _clock(value: datetime | None) -> str:
    return value.astimezone().strftime('%H:%M:%S') if value else '—'


def _context(event: Event, ride: Request | None) -> str:
    if ride is None:
        return labels.EVENT_DETAILS.get(event.detail, event.detail or '—')
    name = ride.passenger_name or f'호출 #{ride.id}'
    prefix = f'{services.name(ride)} · ' if ride.service_type else ''
    return f'{prefix}{name} · {labels.route(ride)}'


class HistoryTabs(QTabWidget):
    """Use server identities for all selections, even while the log is reordered."""

    vehicle_selected = pyqtSignal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.events = _table(('시각 ↓', '차량', '이벤트', '내용'), (75, 84, 88))
        self.requests = _table(
            ('고객', '구간', '차량', '상태', '서비스'), (70, 110, 84, 104)
        )
        self.commands = _table(
            ('시각', '차량', '명령', '대상', '결과'), (75, 84, 88, 80)
        )
        for table, title in (
            (self.events, '실시간 로그'),
            (self.requests, '호출'),
            (self.commands, '명령'),
        ):
            self.addTab(table, title)
            table.itemClicked.connect(self._inspect)
            table.itemActivated.connect(self._inspect)

    def _inspect(self, item: QTableWidgetItem) -> None:
        ident = item.data(Qt.ItemDataRole.UserRole)
        if ident is not None:
            self.vehicle_selected.emit(ident)

    def show_snapshot(self, snapshot: Snapshot) -> None:
        """Refresh only changed history, preserving scroll during position reports."""
        identifiers = {v.number: v.id for v in snapshot.vehicles}
        content = snapshot.requests, snapshot.commands, snapshot.events, identifiers
        if getattr(self, '_last', None) == content:
            return
        self._last = content
        rides = {ride.id: ride for ride in snapshot.requests}
        self.requests.setRowCount(len(snapshot.requests))
        for index, ride in enumerate(snapshot.requests):
            cells = (
                ride.passenger_name or f'호출 #{ride.id}',
                labels.route(ride),
                ride.vehicle_no or '—',
                services.phase(ride),
                services.name(ride),
            )
            _row(
                self.requests,
                index,
                cells,
                identifiers.get(ride.vehicle_no),
                f'호출 #{ride.id} · {ride.pickup} → {ride.destination or "—"}',
                ride.id,
            )
        self.commands.setRowCount(len(snapshot.commands))
        for index, command in enumerate(snapshot.commands):
            cells = (
                _clock(command.issued_at),
                command.vehicle or '—',
                labels.COMMANDS.get(command.type, command.type),
                labels.target(command.target),
                labels.command_status(command.status, command.outcome),
            )
            _row(
                self.commands,
                index,
                cells,
                identifiers.get(command.vehicle),
                f'{command.type} · {command.target or "—"}',
            )
        oldest = datetime.min.replace(tzinfo=UTC)
        events = sorted(
            snapshot.events, key=lambda e: (e.time or oldest, e.id), reverse=True
        )
        self.events.setRowCount(len(events))
        for index, event in enumerate(events):
            ride = rides.get(event.request_id)
            cells = (
                _clock(event.time),
                event.vehicle or '—',
                labels.EVENTS.get(event.type, event.type),
                _context(event, ride),
            )
            _row(
                self.events,
                index,
                cells,
                identifiers.get(event.vehicle),
                f'{event.type} · {event.detail or "—"}',
                event.request_id,
            )
