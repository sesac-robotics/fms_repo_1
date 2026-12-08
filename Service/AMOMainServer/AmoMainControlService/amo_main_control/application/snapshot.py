"""Operations snapshot built from the store in memory (simulation without a DB).

Same keys and meaning as adapters/db/snapshot.py, which reads PostgreSQL. With a
database the PostgreSQL reader is used, so the snapshot shows what was committed.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from amo_main_control.application.records import Event, Vehicle
from amo_main_control.application.store import Store

_LIMIT = 50  # Newest requests and events, as in the PostgreSQL reader.


class MemoryOperations:
    def __init__(self, store: Store) -> None:
        self._store = store

    def __call__(self) -> dict[str, Any]:
        with self._store.transaction() as store:
            vehicles = sorted(store.vehicles.values(), key=lambda v: v.vehicle_no)
            requests = sorted(
                store.requests.values(),
                key=lambda r: (r.received_at, r.id),
                reverse=True,
            )[:_LIMIT]
            # Position in the event list: stable between polls.
            events = [
                (n, e) for n, e in enumerate(store.events) if e.state_scope != 'FMS'
            ][-_LIMIT:]
            return {
                'vehicles': [_vehicle(v) for v in vehicles],
                'requests': [
                    {
                        'id': r.id,
                        'pickup': r.pickup,
                        'destination': r.destination,
                        'status': str(r.status),
                    }
                    for r in requests
                ],
                'events': [_event(store, e, n) for n, e in reversed(events)],
                'signals': [],  # Signals reach Main Control in Stage 8.
            }


def _vehicle(v: Vehicle) -> dict[str, Any]:
    registered = bool(v.epoch)
    return {
        'id': v.id,
        'vehicleNo': v.vehicle_no,
        'status': str(v.state) if registered else 'UNKNOWN',
        'batteryPercent': v.battery.percent,
        'connection': _connection(v),
        'stopReason': str(v.stop_reason) if v.stopped else None,
        'xM': _number(v.x_m) if v.last_seq else None,
        'yM': _number(v.y_m) if v.last_seq else None,
        'yawRad': _number(v.yaw_rad) if v.last_seq else None,
        'speedMps': _number(v.speed_mps) if v.last_seq else None,
        'dispatchEnabled': v.dispatch_enabled,
        'needsOperator': v.awaiting_restart,
    }


def _connection(v: Vehicle) -> str:
    if not v.epoch:
        return 'UNKNOWN'
    return 'CONNECTED' if v.connected else 'DISCONNECTED'


def _event(store: Store, e: Event, index: int) -> dict[str, Any]:
    vehicle = store.vehicles.get(e.vehicle_id) if e.vehicle_id else None
    detail = (
        e.details.get('message')
        or e.details.get('cause')
        or (str(e.result_code) if e.result_code else None)
        or e.producer
    )
    return {
        'id': index + 1,  # Events have no id before they are stored.
        'time': _utc(e.received_at),
        'type': e.type,
        'vehicle': vehicle.vehicle_no if vehicle else None,
        'detail': str(detail),
    }


def _number(value: float) -> float | None:
    return value if math.isfinite(value) else None


def _utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace('+00:00', 'Z')
