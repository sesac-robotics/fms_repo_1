"""Live IF-03 arrival estimates for the assigned customer's current drive."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from math import ceil

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QLabel

from amo_admin.records import Request, Vehicle
from amo_admin.ui import services
from amo_admin.ui.style import STALE_S


def _target(ride: Request, car: Vehicle) -> str | None:
    if (
        car.connection != 'CONNECTED'
        or car.stopped
        or car.needs_operator
        or (car.speed_mps is not None and car.speed_mps <= 0)
        or car.reported_state not in (None, car.status)
        or ride.arrival_reported_at != car.position_at
        or ride.vehicle_no != car.number
        or not ride.dispatch_id
        or ride.dispatch_id < 0
    ):
        return None
    if ride.arrival_target == 'PICKUP' and ride.status == 'ASSIGNED':
        if car.status == 'TO_PICKUP' and ride.service_phase in (None, 'TO_PICKUP'):
            return services.stops(ride)[0]
    if (
        ride.arrival_target == 'DESTINATION'
        and ride.status == 'IN_PROGRESS'
        and ride.destination
        and car.status == 'TO_DEST'
        and ride.service_phase in (None, 'TO_DEST', 'IN_TRANSIT')
    ):
        return '도착'
    return None


def arrival(
    ride: Request | None, car: Vehicle | None, now: datetime
) -> tuple[str, int] | None:
    """Return local arrival text and milliseconds until the next change, or no ETA.

    The positive IF-03 seconds start at the UTC vehicle sample, never at the
    UI poll. Repeated receipt of a sample cannot extend its three-second life.
    """
    if not ride or not car or not (target := _target(ride, car)):
        return None
    seconds, sample = ride.arrival_eta_s, ride.arrival_reported_at
    if not sample or not seconds or (ride.assigned_at and sample < ride.assigned_at):
        return None
    age = (now - sample).total_seconds()
    if not 0 <= age < min(seconds, STALE_S):
        return None
    try:
        due = (sample + timedelta(seconds=seconds)).astimezone()
    except (OverflowError, ValueError):
        return None
    remaining = ceil(seconds - age)
    text = f'{target} 예정 · {due:%H:%M:%S} ({remaining}초)'
    return text, ceil((1 - age % 1) * 1000)


class ArrivalLabel(QLabel):
    """Expire the current sample even when the snapshot stream stalls."""

    def __init__(self) -> None:
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)

    def bind(
        self,
        ride: Request | None,
        car: Vehicle | None,
        now: datetime,
        fallback: str = '',
    ) -> None:
        """Replace the previous assignment. Empty fallback hides an unavailable label."""
        self._timer.stop()
        self._ride, self._car, self._fallback = ride, car, fallback
        self._render(now)

    def invalidate(self) -> None:
        """Discard a running estimate immediately when the staff link drops."""
        if self._timer.isActive():
            self.bind(None, None, datetime.now(UTC), '—' if self._fallback else '')

    def _tick(self) -> None:
        # A stalled feed cannot provide a fresh fallback speed either.
        self._fallback = '—' if self._fallback else ''
        self._render(datetime.now(UTC))

    def _render(self, now: datetime) -> None:
        estimate = arrival(self._ride, self._car, now)
        if estimate:
            text, delay = estimate
            self._timer.start(delay)
        else:
            text = self._fallback
        self.setText(text)
        self.setVisible(bool(text))
