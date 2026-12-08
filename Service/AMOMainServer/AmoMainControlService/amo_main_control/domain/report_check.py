"""Seven-step check of a vehicle report before it may change anything.

Source: FMS 동작 명세, "보고 처리 절차". A report that fails a step is stored as
an event with the result code, but changes no state (principle 3).

Two refinements (to be added to the spec and Interface v2):
- `seq` counts per stream (event, command result, status). ROS 2 keeps order
  within one topic but not between topics, so one shared counter would drop a
  STATE_CHANGED that arrives after a newer status sample.
- Vehicle facts (STATE_CHANGED, STOPPED, EMERGENCY_STOP, RESUMED) skip the
  dispatch and command steps. They describe the vehicle, not the ride, and must
  never be dropped because a dispatch was just cancelled or released.
"""

from __future__ import annotations

from collections.abc import Container, Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from amo_main_control.domain import vehicle_state
from amo_main_control.domain.enums import ResultCode, VehicleEventType, VehicleState


class Stream(StrEnum):
    EVENT = 'event'
    RESULT = 'result'
    STATUS = 'status'


VEHICLE_FACTS = frozenset(
    {
        VehicleEventType.STATE_CHANGED,
        VehicleEventType.STOPPED,
        VehicleEventType.EMERGENCY_STOP,
        VehicleEventType.RESUMED,
    }
)


@dataclass(frozen=True, slots=True)
class Report:
    producer: str
    event_key: str
    vehicle_id: int
    epoch: str
    seq: int
    stream: Stream = Stream.EVENT
    dispatch_id: int = 0  # 0: not about a dispatch.
    command_id: int = 0  # 0: not caused by a command.
    event_type: VehicleEventType | None = None
    state_from: VehicleState | None = None
    state_to: VehicleState | None = None


@dataclass(frozen=True, slots=True)
class VehicleView:
    """What the FMS currently knows about one registered vehicle."""

    epoch: str
    last_seq: Mapping[Stream, int]
    state: VehicleState
    open_dispatch_id: int = 0
    open_command_ids: frozenset[int] = field(default_factory=frozenset)


def check_link(report: Report, vehicle: VehicleView | None) -> ResultCode | None:
    """Steps 2-4: known vehicle, current epoch, increasing seq in its stream."""
    if vehicle is None:
        return ResultCode.UNKNOWN_VEHICLE
    if report.epoch != vehicle.epoch:
        return ResultCode.STALE_EPOCH
    if report.seq <= vehicle.last_seq.get(report.stream, 0):
        return ResultCode.OUT_OF_ORDER
    return None


def check_report(
    report: Report,
    vehicle: VehicleView | None,
    seen_keys: Container[tuple[str, str]],
) -> ResultCode:
    if (report.producer, report.event_key) in seen_keys:
        return ResultCode.DUPLICATE
    failed = check_link(report, vehicle)
    if failed is not None or vehicle is None:
        return failed or ResultCode.UNKNOWN_VEHICLE
    if report.event_type not in VEHICLE_FACTS:
        if report.dispatch_id != vehicle.open_dispatch_id:
            return ResultCode.OTHER_DISPATCH
        if report.command_id and report.command_id not in vehicle.open_command_ids:
            return ResultCode.UNKNOWN_COMMAND
    if report.event_type is VehicleEventType.STATE_CHANGED:
        if report.state_from is not vehicle.state or report.state_to is None:
            return ResultCode.INVALID_TRANSITION
        if vehicle_state.find(report.state_from, report.state_to) is None:
            return ResultCode.INVALID_TRANSITION
    return ResultCode.APPLIED


def check_status(report: Report, vehicle: VehicleView | None) -> ResultCode:
    return check_link(report, vehicle) or ResultCode.APPLIED
