"""Mutable records the services work on (stand-ins for the DB rows).

Names follow the DB tables in Data Structure v2. The in-memory store keeps them
until the PostgreSQL adapter replaces it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from amo_main_control.domain.battery import BatteryFilter
from amo_main_control.domain.cargo import CargoStep
from amo_main_control.domain.enums import (
    CommandStatus,
    CommandType,
    DispatchStatus,
    EndReason,
    RequestStatus,
    ResultCode,
    ServiceType,
    StopReason,
    VehicleState,
    WaitReason,
)


@dataclass(frozen=True, slots=True)
class ArrivalEstimate:
    """Whole real seconds from a moving pose, scoped to its accepted drive."""

    command_id: int
    target: str
    seconds: int


@dataclass(slots=True)
class Vehicle:
    id: int
    vehicle_no: str
    dispatch_enabled: bool = True
    epoch: str = ''  # Empty until the vehicle registers.
    last_seq: dict[str, int] = field(default_factory=dict)  # Per report stream.
    connected: bool = False
    # Set when a vehicle reconnects with a new epoch: no new commands until an
    # operator approves the restart (FMS 동작 명세 principle 5, E-1).
    awaiting_restart: bool = False
    # Any stop the vehicle reported (STOPPED, EMERGENCY_STOP), whatever the
    # reason field says. Cleared only by RESUMED.
    stopped: bool = False
    # The vehicle may be heading to a ride that was taken away while it could
    # not be reached: send it to the depot as soon as it may move.
    needs_home: bool = False
    state: VehicleState = VehicleState.CHARGING
    stop_reason: StopReason = StopReason.NONE
    x_m: float = 0.0
    y_m: float = 0.0
    yaw_rad: float = 0.0
    speed_mps: float = 0.0
    battery: BatteryFilter = field(default_factory=BatteryFilter)
    last_report_at: datetime | None = None
    # Only accepted status samples describe a pose. ACKs also update last_report_at.
    position_at: datetime | None = None
    position_dispatch_id: int | None = None
    remaining_distance_m: float | None = None  # Same sample and dispatch as pose.
    arrival: ArrivalEstimate | None = None
    state_since: datetime | None = None
    state_mismatch_since: datetime | None = None
    # The vehicle's own state in its latest status sample (never the FMS state).
    reported_state: VehicleState | None = None


@dataclass(slots=True)
class RideRequest:
    id: int
    user_id: int
    idempotency_key: str
    pickup: str
    destination: str | None
    received_at: datetime
    status: RequestStatus = RequestStatus.RECEIVED
    wait_reason: WaitReason | None = None
    called_at: datetime | None = None
    service_type: ServiceType = ServiceType.ONE_WAY
    rental_duration_s: int | None = None
    rental_remaining_s: float | None = None
    cargo_step: CargoStep | None = None
    cart_id: str | None = None
    rental_deadline: datetime | None = None
    rental_return_requested: bool = False
    cargo_arrival_command_id: int | None = None
    cargo_evidence_from: datetime | None = None
    managed: bool = True

    def remaining_at(self, now: datetime) -> float | None:
        """Return seconds left at an aware UTC instant, including after a restart."""
        if self.rental_deadline is not None:
            return max(0.0, (self.rental_deadline - now).total_seconds())
        return self.rental_remaining_s

    @property
    def visible_destination(self) -> str | None:
        """Keep a simulated rental's planned leg private until the handover."""
        if (
            self.managed
            and self.service_type is ServiceType.RENT
            and self.rental_remaining_s is None
        ):
            return None
        return self.destination


@dataclass(slots=True)
class Dispatch:
    id: int
    request_id: int
    vehicle_id: int
    assigned_at: datetime
    pickup_eta_s: float | None
    status: DispatchStatus = DispatchStatus.ASSIGNED
    ended_at: datetime | None = None
    end_reason: EndReason | None = None


@dataclass(slots=True)
class Command:
    id: int
    vehicle_id: int
    dispatch_id: int
    type: CommandType
    params: dict[str, str]
    epoch: str
    issued_at: datetime
    status: CommandStatus = CommandStatus.ISSUED
    settled_at: datetime | None = None
    outcome: str = ''
    valid_until: datetime | None = None


@dataclass(slots=True)
class Event:
    producer: str
    event_key: str
    type: str
    received_at: datetime
    vehicle_id: int | None = None
    request_id: int | None = None
    dispatch_id: int | None = None
    command_id: int | None = None
    result_code: ResultCode | None = None
    details: dict[str, Any] = field(default_factory=dict)
    # Where the event stands in a vehicle's report stream (DB state_* columns).
    state_scope: str | None = None  # VEHICLE: the vehicle state became state_to.
    state_from: VehicleState | None = None
    state_to: VehicleState | None = None
    epoch: str | None = None
    seq: int | None = None
