"""The operations snapshot as typed records (keys in interfaces/tcp/README.md).

Parsing is lenient: a missing or malformed field becomes None or a default, so
an older or newer server still draws. Times are UTC.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from amo_admin.records import Bay, Command, Event, Request, Snapshot, Vehicle
from amo_admin.signal_state import parse_signals


def parse(document: Any, received_at: datetime | None = None) -> Snapshot:
    """Raise ValueError only if the document is not an object at all."""
    if not isinstance(document, dict):
        raise ValueError('snapshot is not an object')
    return Snapshot(
        vehicles=tuple(_rows(document, 'vehicles', _vehicle)),
        requests=tuple(_rows(document, 'requests', _request)),
        events=tuple(_rows(document, 'events', _event)),
        commands=tuple(_rows(document, 'commands', _command)),
        signals=parse_signals(document.get('signals'), _time),
        received_at=received_at or datetime.now(UTC),
    )


def _rows(document: dict, key: str, build) -> list:
    rows = document.get(key)
    if not isinstance(rows, list):
        return []
    out = []
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get('id'), int):
            out.append(build(row))
    return out


def _bay(value: Any) -> Bay | None:
    if not isinstance(value, dict) or not _text(value.get('place')):
        return None
    return Bay(
        _text(value.get('place')),
        _text(value.get('purpose')),
        _text(value.get('status')),
        _time(value.get('enteredAt')),
        _time(value.get('allocatedAt')),
    )


def _vehicle(r: dict) -> Vehicle:
    return Vehicle(
        id=r['id'],
        number=str(r.get('vehicleNo') or f'#{r["id"]}'),
        status=str(r.get('status') or 'UNKNOWN'),
        connection=str(r.get('connection') or 'UNKNOWN'),
        battery_percent=_number(r.get('batteryPercent')),
        stop_reason=_text(r.get('stopReason')),
        x_m=_number(r.get('xM')),
        y_m=_number(r.get('yM')),
        yaw_rad=_number(r.get('yawRad')),
        speed_mps=_number(r.get('speedMps')),
        dispatch_enabled=r.get('dispatchEnabled') is not False,
        needs_operator=r.get('needsOperator') is True,
        last_report_at=_time(r.get('lastReportAt')),
        unavailable_reason=_text(r.get('unavailableReason')),
        battery_voltage_v=_number(r.get('batteryVoltageV')),
        battery_level=_text(r.get('batteryLevel')),
        reported_state=_text(r.get('reportedState')),
        position_at=_time(r.get('positionAt')),
        state_since=_time(r.get('stateSince')),
        bay=_bay(r.get('bay')),
    )


def _request(r: dict) -> Request:
    eta = r.get('arrivalEtaS')
    return Request(
        r['id'],
        str(r.get('pickup') or '?'),
        _text(r.get('destination')),
        str(r.get('status') or 'UNKNOWN'),
        _text(r.get('passengerName')),
        _text(r.get('vehicleNo')),
        service_type=_text(r.get('serviceType')),
        received_at=_time(r.get('receivedAt')),
        assigned_at=_time(r.get('assignedAt')),
        dispatch_id=r.get('dispatchId') if type(r.get('dispatchId')) is int else None,
        pickup_eta_s=_number(r.get('pickupEtaS')),
        rental_duration_s=_number(r.get('rentalDurationS')),
        rental_remaining_s=_number(r.get('rentalRemainingS')),
        service_phase=_text(r.get('servicePhase')),
        arrival_eta_s=eta if type(eta) is int and eta > 0 else None,
        arrival_target=_text(r.get('arrivalTarget')),
        arrival_reported_at=_time(r.get('arrivalReportedAt'), require_zone=True),
    )


def _event(r: dict) -> Event:
    request_id = r.get('requestId')
    return Event(
        r['id'],
        _time(r.get('time')),
        str(r.get('type') or '?'),
        _text(r.get('vehicle')),
        _text(r.get('detail')),
        request_id if type(request_id) is int else None,
    )


def _command(r: dict) -> Command:
    return Command(
        r['id'], _text(r.get('vehicle')), str(r.get('type') or '?'),
        _text(r.get('target')), str(r.get('status') or 'UNKNOWN'),
        _text(r.get('outcome')), _time(r.get('issuedAt')), _time(r.get('settledAt')),
    )  # fmt: skip


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _time(value: Any, *, require_zone: bool = False) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    if require_zone and parsed.tzinfo is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
