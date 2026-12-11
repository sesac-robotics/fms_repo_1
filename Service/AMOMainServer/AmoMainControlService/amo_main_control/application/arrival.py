"""Dispatch-aware wait commands sent only on a checked arrival event."""

from amo_main_control.application.context import FmsContext
from amo_main_control.application.messages import VehicleEventReport
from amo_main_control.application.records import Vehicle
from amo_main_control.domain.cargo import UNLOAD, CargoStep
from amo_main_control.domain.enums import CommandType
from amo_main_control.domain.enums import VehicleState as S


def wait_at_stop(ctx: FmsContext, car: Vehicle, report: VehicleEventReport) -> None:
    """Keep loading, rental expiry and passenger stops distinct. Runs in transaction."""
    dispatch = ctx.store.dispatches.get(report.dispatch_id)
    if not dispatch:
        return
    ride = ctx.store.requests[dispatch.request_id]
    if not ride.managed:
        return
    if ride.cargo_step:
        ride.cargo_arrival_command_id = report.command_id
        ride.cargo_evidence_from = ctx.now()
    if car.state is S.TO_PICKUP:
        wait = S.WAIT_BOARDING
    elif car.state is S.TO_DEST:
        wait = (
            S.RETURN_WAIT
            if ride.rental_return_requested or ride.remaining_at(ctx.now()) == 0
            else S.STOPPED_WAIT
        )
    elif (
        car.state is S.TO_CARGO_DEPOT
        and report.place_key == UNLOAD
        and ride.cargo_step == CargoStep.DECOUPLE
    ):
        wait = S.DECOUPLE_WAIT
    else:
        return  # Enter COUPLE_WAIT only after the loading observation.
    ctx.issue(car, dispatch.id, CommandType.ENTER_WAIT, wait_mode=wait)
