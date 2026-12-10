"""Operations snapshot built from the store in memory (simulation without a DB).

Same keys and meaning as adapters/db/snapshot.py, which reads PostgreSQL. With a
database the PostgreSQL reader is used, so the snapshot shows what was committed.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from amo_main_control.application.records import Event, Vehicle
from amo_main_control.application.snapshot_format import (
    COMMAND_LIMIT,
    LIMIT,
    command_row,
    utc,
)
from amo_main_control.application.store import Store
from amo_main_control.domain import dispatch_policy as policy


class MemoryOperations:
    def __init__(
        self,
        store: Store,
        energy: policy.EnergyRule | None = None,
        signals: Callable[[], list[dict[str, Any]]] | None = None,
    ) -> None:
        """`signals`: latest signal controller states (simulation), if any."""
        self._store = store
        self._energy = energy or policy.EnergyRule()
        self._signals = signals or list

    def __call__(self) -> dict[str, Any]:
        with self._store.transaction() as store:
            vehicles = sorted(store.vehicles.values(), key=lambda v: v.vehicle_no)
            requests = sorted(
                store.requests.values(),
                key=lambda r: (r.received_at, r.id),
                reverse=True,
            )[:LIMIT]
            # Position in the event list: stable between polls.
            events = [
                (n, e) for n, e in enumerate(store.events) if e.state_scope != 'FMS'
            ][-LIMIT:]
            commands = sorted(store.commands.values(), key=lambda c: -c.id)
            return {
                'vehicles': [self._vehicle(store, v) for v in vehicles],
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
                'commands': [
                    command_row(
                        c.id,
                        _vehicle_no(store, c.vehicle_id),
                        str(c.type),
                        c.params,
                        str(c.status),
                        c.outcome,
                        c.issued_at,
                        c.settled_at,
                    )  # fmt: skip
                    for c in commands[:COMMAND_LIMIT]
                ],
                'signals': self._signals(),
            }

    def _vehicle(self, store: Store, v: Vehicle) -> dict[str, Any]:
        registered, sampled = bool(v.epoch), bool(v.last_seq)
        candidate = policy.Candidate(
            vehicle_id=v.id,
            state=v.state,
            dispatch_enabled=v.dispatch_enabled,
            connected=v.connected,
            paused=v.awaiting_restart or v.stopped,
            has_open_dispatch=store.open_dispatch_of_vehicle(v.id) is not None,
            battery_percent=v.battery.percent,
            pickup_eta_s=None,
        )
        return {
            'id': v.id,
            'vehicleNo': v.vehicle_no,
            'status': str(v.state) if registered else 'UNKNOWN',
            'batteryPercent': v.battery.percent,
            'connection': _connection(v),
            'stopReason': str(v.stop_reason) if v.stopped else None,
            'xM': _number(v.x_m) if sampled else None,
            'yM': _number(v.y_m) if sampled else None,
            'yawRad': _number(v.yaw_rad) if sampled else None,
            'speedMps': _number(v.speed_mps) if sampled else None,
            'dispatchEnabled': v.dispatch_enabled,
            'needsOperator': v.awaiting_restart,
            'lastReportAt': utc(v.last_report_at),
            'unavailableReason': (
                policy.unavailable_reason(candidate, self._energy)
                if registered
                else 'NOT_REGISTERED'
            ),
        }


def _connection(v: Vehicle) -> str:
    if not v.epoch:
        return 'UNKNOWN'
    return 'CONNECTED' if v.connected else 'DISCONNECTED'


def _vehicle_no(store: Store, vehicle_id: int | None) -> str | None:
    vehicle = store.vehicles.get(vehicle_id) if vehicle_id else None
    return vehicle.vehicle_no if vehicle else None


def _event(store: Store, e: Event, index: int) -> dict[str, Any]:
    detail = (
        e.details.get('message')
        or e.details.get('cause')
        or (str(e.result_code) if e.result_code else None)
        or e.producer
    )
    return {
        'id': index + 1,  # Events have no id before they are stored.
        'time': utc(e.received_at),
        'type': e.type,
        'vehicle': _vehicle_no(store, e.vehicle_id),
        'detail': str(detail),
    }


def _number(value: float) -> float | None:
    return value if math.isfinite(value) else None
