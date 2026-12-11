"""Confirm ordered cargo evidence for one stationary cart and dispatch."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from amo_main_control.application import motion
from amo_main_control.application.context import FmsContext
from amo_main_control.domain import request_state
from amo_main_control.domain.cargo import CargoStep, expected_stop
from amo_main_control.domain.enums import (
    CommandStatus,
    CommandType,
    DispatchStatus,
    EndReason,
    RequestStatus,
    VehicleState,
)


@dataclass(frozen=True, slots=True)
class CargoObservation:
    """One IF-13 confirmation. External sources must supply a UTC time and key."""

    vehicle_id: int
    dispatch_id: int
    cart_id: str
    place: str
    step: CargoStep
    observed_at: datetime | None = None
    observation_key: str | None = None


_NEXT = {
    CargoStep.LOAD: CargoStep.COUPLE,
    CargoStep.COUPLE: CargoStep.LOADED_PROFILE,
    CargoStep.LOADED_PROFILE: CargoStep.PICKUP,
    CargoStep.PICKUP: CargoStep.DELIVERY,
    CargoStep.DELIVERY: CargoStep.DECOUPLE,
    CargoStep.DECOUPLE: CargoStep.NORMAL_PROFILE,
}


def confirm(ctx: FmsContext, observation: CargoObservation) -> bool:
    """Accept a new, expected observation only after matching command and arrival.

    A wrong cart, stale dispatch, moving vehicle or duplicate cannot advance the
    job. Exact authenticated retries acknowledge the original result.
    """
    if not observation.cart_id.strip():
        return False
    step, vehicle_id = observation.step, observation.vehicle_id
    with ctx.store.transaction() as store:
        evidence = {
            'vehicleId': vehicle_id,
            'dispatchId': observation.dispatch_id,
            'cartId': observation.cart_id,
            'place': observation.place,
            'step': step.value,
            'simulated': ctx.settings.simulated_services,
        }
        observed = observation.observed_at
        if not ctx.settings.simulated_services:
            if (
                not observation.observation_key
                or observed is None
                or observed.tzinfo is None
            ):
                return False
            evidence['observedAt'] = observed.isoformat()
            key = 'cargo-observed-' + observation.observation_key
            previous = store.event_details(key)
            if previous is not None:
                return previous == evidence
        else:
            key = f'cargo-{observation.dispatch_id}-{step}'
        dispatch = store.open_dispatch_of_vehicle(vehicle_id)
        if not dispatch or dispatch.id != observation.dispatch_id:
            return False
        ride = store.requests[dispatch.request_id]
        vehicle = store.vehicles[vehicle_id]
        if not ride.managed or ride.cargo_step != step or not motion.is_ready(vehicle):
            return False
        if ride.cart_id is not None and ride.cart_id != observation.cart_id:
            return False
        if step is CargoStep.LOAD and any(
            r.cart_id == observation.cart_id and r.cargo_step
            for r in store.requests.values()
        ):
            return False
        state, place = expected_stop(step, ride.pickup, ride.destination)
        drive = motion.latest_drive(ctx, vehicle)
        if (
            vehicle.state != state
            or place != observation.place
            or drive is None
            or drive.dispatch_id != dispatch.id
            or drive.status != CommandStatus.COMPLETED
            or drive.params.get('target_place_key') != place
            or ride.cargo_arrival_command_id != drive.id
        ):
            return False
        if observed is not None and (
            drive.settled_at is None
            or observed < drive.settled_at
            or ride.cargo_evidence_from is None
            or observed < ride.cargo_evidence_from
            or vehicle.state_since is None
            or observed < vehicle.state_since
            or not timedelta(0) <= ctx.now() - observed <= timedelta(seconds=5)
        ):
            return False
        ride.cargo_evidence_from = observed or ctx.now()
        ride.cart_id = observation.cart_id
        ride.cargo_step = _NEXT.get(step)
        ctx.event(
            step.value,
            key,
            vehicle_id=vehicle_id,
            request_id=ride.id,
            dispatch_id=dispatch.id,
            details=evidence,
        )
        if step is CargoStep.LOAD:
            ctx.issue(
                vehicle,
                dispatch.id,
                CommandType.ENTER_WAIT,
                wait_mode=VehicleState.COUPLE_WAIT,
            )
        elif step is CargoStep.PICKUP:
            ride.status = request_state.advance(ride.status, RequestStatus.IN_PROGRESS)
        elif step is CargoStep.NORMAL_PROFILE:
            ride.status = request_state.advance(ride.status, RequestStatus.COMPLETED)
            dispatch.status = DispatchStatus.COMPLETED
            dispatch.ended_at = ctx.now()
            dispatch.end_reason = EndReason.TRIP_COMPLETED
        motion.resume(ctx, vehicle)
    ctx.flush()
    return True
