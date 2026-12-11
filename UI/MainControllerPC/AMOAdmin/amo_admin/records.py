"""Typed staff records from IF-03. Each timestamp identifies a UTC instant."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from amo_admin.signal_state import SignalState


@dataclass(frozen=True, slots=True)
class Bay:
    """An active IF-10 allocation. Occupancy and charger state are separate."""

    place: str | None
    purpose: str | None
    status: str | None
    entered_at: datetime | None
    allocated_at: datetime | None


@dataclass(frozen=True, slots=True)
class Vehicle:
    """One IF-03 vehicle. Map coordinates use metres and yaw uses radians."""

    id: int
    number: str
    status: str
    connection: str
    battery_percent: float | None = None
    stop_reason: str | None = None
    x_m: float | None = None
    y_m: float | None = None
    yaw_rad: float | None = None
    speed_mps: float | None = None
    dispatch_enabled: bool = True
    needs_operator: bool = False
    last_report_at: datetime | None = None
    unavailable_reason: str | None = None
    battery_voltage_v: float | None = None
    battery_level: str | None = None
    reported_state: str | None = None
    position_at: datetime | None = None
    state_since: datetime | None = None
    bay: Bay | None = None

    @property
    def charger_fault(self) -> bool:
        """Only an explicit fault from the bay establishes a charger error."""
        return self.bay is not None and self.bay.status == 'FAULT'

    @property
    def stopped(self) -> bool:
        return self.stop_reason is not None

    @property
    def needs_attention(self) -> bool:
        """Shown in the alert list: the operator should look at it."""
        # A vehicle that never registered (UNKNOWN) may simply be switched off.
        lost = self.connection == 'DISCONNECTED'
        return self.needs_operator or self.stopped or lost or self.charger_fault

    def age_s(self, now: datetime) -> float | None:
        if self.last_report_at is None:
            return None
        return max(0.0, (now - self.last_report_at).total_seconds())


@dataclass(frozen=True, slots=True)
class Request:
    id: int
    pickup: str
    destination: str | None
    status: str
    passenger_name: str | None = None
    vehicle_no: str | None = None
    service_type: str | None = None
    received_at: datetime | None = None
    assigned_at: datetime | None = None
    dispatch_id: int | None = None
    pickup_eta_s: float | None = None
    rental_duration_s: float | None = None
    rental_remaining_s: float | None = None
    service_phase: str | None = None
    arrival_eta_s: int | None = None
    arrival_target: str | None = None
    arrival_reported_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Event:
    id: int
    time: datetime | None
    type: str
    vehicle: str | None
    detail: str | None
    request_id: int | None = None


@dataclass(frozen=True, slots=True)
class Command:
    id: int
    vehicle: str | None
    type: str
    target: str | None
    status: str
    outcome: str | None
    issued_at: datetime | None
    settled_at: datetime | None


@dataclass(frozen=True, slots=True)
class Snapshot:
    vehicles: tuple[Vehicle, ...] = ()
    requests: tuple[Request, ...] = ()
    events: tuple[Event, ...] = ()
    commands: tuple[Command, ...] = ()
    signals: tuple[SignalState, ...] = ()
    received_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def vehicle(self, vehicle_id: int) -> Vehicle | None:
        return next((v for v in self.vehicles if v.id == vehicle_id), None)
