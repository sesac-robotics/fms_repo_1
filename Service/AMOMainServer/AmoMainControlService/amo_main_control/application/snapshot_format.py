"""Shared shape of the operations snapshot (memory and PostgreSQL readers).

Added in Stage 5 for the FMS screen (관제 기술조사 · Pinky Pro 다중 차량 관제):
- `commands[]`: the newest commands, so the screen can tell "sent, no answer
  yet" (`ISSUED`) from accepted, done, refused or lost (`FAILED` `NO_ACK`).
- per vehicle `lastReportAt`: when anything last came from it, to show how old
  a position is; `unavailableReason`: why it cannot take a ride now.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from amo_main_control.application.service_view import phase, remaining

LIMIT = 50  # Newest requests and events.
COMMAND_LIMIT = 20


def utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace('+00:00', 'Z')


def bay_row(
    place: str | None,
    purpose: str | None,
    status: str | None,
    allocated_at: datetime | None,
    entered_at: datetime | None,
) -> dict[str, Any] | None:
    """Project an open IF-10 allocation with UTC times, never infer charging."""
    if place is None:
        return None
    return {
        'place': place,
        'purpose': purpose,
        'status': status,
        'allocatedAt': utc(allocated_at),
        'enteredAt': utc(entered_at),
    }


def request_row(
    *,
    id: int,
    pickup: str,
    destination: str | None,
    status: str,
    passenger_name: str | None,
    vehicle_no: str | None,
    service_type: str,
    received_at: datetime,
    dispatch_id: int | None,
    assigned_at: datetime | None,
    pickup_eta_s: float | None,
    rental_duration_s: int | None = None,
    rental_remaining_s: float | None = None,
    vehicle_state: str | None = None,
) -> dict[str, Any]:
    """Show the current assignment only. ETA is seconds from assignment, not now."""
    return {
        'id': id,
        'pickup': pickup,
        'destination': destination,
        'status': status,
        'passengerName': passenger_name,
        'vehicleNo': vehicle_no,
        'serviceType': service_type,
        'servicePhase': phase(service_type, status, vehicle_state),
        'rentalRemainingS': remaining(rental_remaining_s),
        'receivedAt': utc(received_at),
        'dispatchId': dispatch_id,
        'assignedAt': utc(assigned_at),
        'pickupEtaS': round(pickup_eta_s, 6) if pickup_eta_s is not None else None,
        'arrivalEtaS': None,
        'arrivalTarget': None,
        'arrivalReportedAt': None,
        'rentalDurationS': rental_duration_s,
    }


def command_row(
    command_id: int,
    vehicle_no: str | None,
    command_type: str,
    params: dict[str, Any],
    status: str,
    outcome: str | None,
    issued_at: datetime,
    settled_at: datetime | None,
) -> dict[str, Any]:
    target = ' '.join(
        str(params[k])
        for k in ('target_kind', 'target_place_key', 'wait_mode')
        if params.get(k)
    )
    return {
        'id': command_id,
        'vehicle': vehicle_no,
        'type': command_type,
        'target': target or None,
        'status': status,
        'outcome': outcome or None,
        'issuedAt': utc(issued_at),
        'settledAt': utc(settled_at),
    }
