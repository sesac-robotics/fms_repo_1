"""Customer arrival time belongs to a single moving status sample and drive."""

from math import ceil, isfinite

from amo_main_control.application import motion
from amo_main_control.application.context import FmsContext
from amo_main_control.application.messages import VehicleStatusReport
from amo_main_control.application.records import ArrivalEstimate, RideRequest, Vehicle
from amo_main_control.domain.enums import (
    CommandStatus,
    RequestStatus,
    StopReason,
    TargetKind,
    VehicleState,
)


def record_progress(ctx: FmsContext, car: Vehicle, report: VehicleStatusReport) -> None:
    """Replace route measurements only on acceptance of a new position report."""
    car.remaining_distance_m = (
        report.extra.get('remainingDistanceMeters')
        if ctx.settings.simulated_services
        and report.dispatch_id
        and report.state == VehicleState.TO_DEST
        else None
    )
    car.arrival = _estimate(ctx, car, report)


def _estimate(
    ctx: FmsContext, car: Vehicle, report: VehicleStatusReport
) -> ArrivalEstimate | None:
    if (
        not report.dispatch_id
        or not motion.is_ready(car)
        or report.state != car.state
        or report.stop_reason != StopReason.NONE
        or not isfinite(report.speed_mps)
        or report.speed_mps <= 0
        or not isfinite(report.x_m)
        or not isfinite(report.y_m)
    ):
        return None
    if report.state == VehicleState.TO_PICKUP:
        kind, target = TargetKind.PICKUP, 'PICKUP'
    elif report.state == VehicleState.TO_DEST:
        kind, target = TargetKind.DEST, 'DESTINATION'
    else:
        return None
    drive = motion.latest_drive(ctx, car)
    if (
        drive is None
        or drive.status != CommandStatus.ACCEPTED
        or drive.dispatch_id != report.dispatch_id
        or drive.params.get('target_kind') != kind
        or not drive.params.get('target_place_key')
    ):
        return None
    # Mock routes account for each lane's speed limit and the presentation clock.
    # IF-05 has no remaining route field. Use the same planner as dispatch.
    seconds = report.extra.get('arrivalEtaS')
    if seconds is None:
        seconds = ctx.routes.from_pose(
            report.x_m, report.y_m, drive.params['target_place_key']
        )
    if type(seconds) not in (int, float) or not isfinite(seconds) or seconds <= 0:
        return None
    return ArrivalEstimate(drive.id, target, ceil(seconds))


def current_estimate(
    ctx: FmsContext, car: Vehicle, ride: RideRequest
) -> ArrivalEstimate | None:
    """Recheck a fresh owner's sample after any intervening event or command."""
    estimate = car.arrival
    if (
        estimate is None
        or ctx.link is None
        or not motion.is_ready(car)
        or car.stop_reason != StopReason.NONE
        or car.reported_state != car.state
    ):
        return None
    drive = ctx.store.commands.get(estimate.command_id)
    if (
        drive is None
        or drive.status != CommandStatus.ACCEPTED
        or drive.epoch != car.epoch
        or drive.dispatch_id != car.position_dispatch_id
    ):
        return None
    if estimate.target == 'PICKUP':
        if ride.status != RequestStatus.ASSIGNED or car.state != VehicleState.TO_PICKUP:
            return None
        stop = ride.pickup
    else:
        if (
            ride.status != RequestStatus.IN_PROGRESS
            or car.state != VehicleState.TO_DEST
        ):
            return None
        stop = ride.visible_destination
    return estimate if stop and drive.params.get('target_place_key') == stop else None
