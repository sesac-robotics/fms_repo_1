"""IF-04/05 service profile of amo_msgs. No ROS resources or clocks are owned here.

Report decoders raise ValueError for malformed, future or stale data. The caller
supplies an aware UTC-compatible receipt time and a positive maximum source age.
Source stamps use Unix nanoseconds independently of local timeout accounting.
"""

from datetime import UTC, datetime, timedelta
from math import isfinite

from amo_msgs.msg import CommandResult, VehicleCommand, VehicleEvent, VehicleStatus
from amo_msgs.srv import RegisterVehicle
from builtin_interfaces.msg import Time

from amo_main_control.adapters.ros.vehicle_targets import validate_target
from amo_main_control.application import messages as app
from amo_main_control.application.link_service import UnknownVehicle, VehicleLinkService
from amo_main_control.domain.battery import BatteryConfig, voltage_of
from amo_main_control.domain.enums import (
    CommandResult as Result,
)
from amo_main_control.domain.enums import (
    StopReason,
    VehicleEventType,
    VehicleState,
)

_BATTERY = BatteryConfig()
_SECOND = 1_000_000_000
_ZERO = datetime(1970, 1, 1, tzinfo=UTC)


def _ns(value: timedelta) -> int:
    return (value.days * 86400 + value.seconds) * _SECOND + value.microseconds * 1000


def _source(
    msg: CommandResult | VehicleEvent | VehicleStatus,
    stamp: Time,
    now: datetime,
    max_age: timedelta,
) -> int:
    if msg.vehicle_id <= 0 or not msg.epoch.strip() or not 0 < msg.seq < 2**63:
        raise ValueError('Invalid vehicle, epoch or report sequence')
    if now.utcoffset() is None or max_age <= timedelta(0):
        raise ValueError('Require aware receipt time and positive maximum age')
    source = stamp.sec * _SECOND + stamp.nanosec
    if (
        source <= 0
        or stamp.nanosec >= _SECOND
        or not 0 <= _ns(now - _ZERO) - source <= _ns(max_age)
    ):
        raise ValueError('Invalid, future or stale source timestamp')
    return source


def register_vehicle(
    request: RegisterVehicle.Request,
    links: VehicleLinkService,
) -> RegisterVehicle.Response:
    """Issue a new epoch for a known vehicle. Invalid requests return zero/empty."""
    try:
        state = VehicleState(request.state)
    except ValueError:
        return RegisterVehicle.Response()
    try:
        vehicle_id, epoch = links.register(request.vehicle_no, state)
    except UnknownVehicle:
        return RegisterVehicle.Response()
    return RegisterVehicle.Response(vehicle_id=vehicle_id, epoch=epoch)


def command_message(command: app.VehicleCommand, *, now: datetime) -> VehicleCommand:
    """Encode an unexpired service command. Raise ValueError before any publication."""
    until = command.valid_until
    if (
        until is None
        or until.utcoffset() is None
        or now.utcoffset() is None
        or until <= now
        or not 0 < command.command_id < 2**63
        or not 0 < command.vehicle_id < 2**63
        or not 0 <= command.dispatch_id < 2**63
        or not command.epoch.strip()
    ):
        raise ValueError('Invalid command identity or deadline')
    validate_target(command)
    sec, ns = divmod(_ns(until - _ZERO), _SECOND)
    if not 0 < sec < 2**31:
        raise ValueError('Deadline out of range')
    return VehicleCommand(
        command_id=command.command_id,
        vehicle_id=command.vehicle_id,
        dispatch_id=command.dispatch_id,
        epoch=command.epoch,
        type=command.type.value,
        target_kind=str(command.target_kind),
        target_place_key=command.target_place_key,
        wait_mode=str(command.wait_mode),
        reason_code=str(command.reason_code),
        valid_until=Time(sec=sec, nanosec=ns),
    )


def result_report(
    msg: CommandResult, *, now: datetime, max_age: timedelta
) -> app.CommandResultReport:
    """Decode an acknowledgment or settlement for a positive command ID."""
    stamp = _source(msg, msg.stamp, now, max_age)
    if msg.command_id <= 0 or msg.applied_revision_no != -1:
        raise ValueError('Invalid command or unsupported route revision')
    return app.CommandResultReport(
        msg.command_id,
        msg.vehicle_id,
        msg.epoch,
        msg.seq,
        Result(msg.result),
        msg.reason_code,
        source_ns=stamp,
    )


def event_report(
    msg: VehicleEvent, *, now: datetime, max_age: timedelta
) -> app.VehicleEventReport:
    """Decode an observed event. The service verifies its current assignment."""
    stamp = _source(msg, msg.occurred_at, now, max_age)
    if not msg.event_key.strip() or min(msg.command_id, msg.dispatch_id) < 0:
        raise ValueError('Invalid event identity')
    if msg.revision_no or msg.intersection_key:
        raise ValueError('Unsupported route or intersection event')
    kind = VehicleEventType(msg.type)
    before = VehicleState(msg.state_from) if msg.state_from else None
    after = VehicleState(msg.state_to) if msg.state_to else None
    if kind is VehicleEventType.STATE_CHANGED and (before is None or after is None):
        raise ValueError('Incomplete state change')
    return app.VehicleEventReport(
        msg.event_key,
        msg.vehicle_id,
        msg.dispatch_id,
        msg.command_id,
        msg.epoch,
        msg.seq,
        kind,
        before,
        after,
        msg.place_key,
        StopReason(msg.stop_reason),
        source_ns=stamp,
    )


def status_report(
    msg: VehicleStatus,
    *,
    now: datetime,
    max_age: timedelta,
    battery: BatteryConfig = _BATTERY,
) -> app.VehicleStatusReport:
    """Decode map metres, radians and m/s. Reconstruct volts using the given curve."""
    stamp = _source(msg, msg.observed_at, now, max_age)
    if not all(isfinite(v) for v in (msg.x_m, msg.y_m, msg.yaw_rad, msg.speed_mps)):
        raise ValueError('Non-finite telemetry')
    if msg.dispatch_id < 0 or not 0 <= msg.battery_pct <= 100:
        raise ValueError('Invalid assignment or battery percentage')
    return app.VehicleStatusReport(
        msg.vehicle_id,
        msg.epoch,
        msg.seq,
        VehicleState(msg.state),
        msg.x_m,
        msg.y_m,
        msg.yaw_rad,
        msg.speed_mps,
        voltage_of(msg.battery_pct, battery.curve),
        StopReason(msg.stop_reason),
        dispatch_id=msg.dispatch_id,
        source_ns=stamp,
    )
