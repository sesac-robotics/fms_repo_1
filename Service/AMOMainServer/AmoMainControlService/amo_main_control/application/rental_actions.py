"""Owner commands are separate from trusted passenger observations."""

from amo_main_control.application import motion
from amo_main_control.application.context import FmsContext
from amo_main_control.application.ride_service import (
    InvalidRide,
    NotFound,
    UnsupportedService,
)
from amo_main_control.domain.enums import RequestStatus, ServiceType, VehicleState


class RentalConflict(UnsupportedService):
    """This rental cannot be changed in its current phase."""

    code = 'RENTAL_CONFLICT'


def change_rental(
    ctx: FmsContext, user_id: int, request_id: int, destination: str | None
) -> None:
    """Choose the first drive or request a return at the next confirmed safe stop.

    A repeated action is a no-op. A return never interrupts a drive or releases
    a car. Only trusted alighting evidence can do that.
    """
    with ctx.store.transaction() as store:
        ride = store.requests.get(request_id)
        if ride is None or ride.user_id != user_id:
            raise NotFound('Unknown rental')
        if ride.service_type != ServiceType.RENT or not ride.managed:
            raise RentalConflict('Expected a managed rental')
        if ctx.settings.simulated_services:
            raise RentalConflict('Scripted rental')
        if (destination and destination == ride.destination) or (
            destination is None and ride.rental_return_requested
        ):
            return
        dispatch = store.open_dispatch_of_request(request_id)
        if ride.status != RequestStatus.IN_PROGRESS or not dispatch:
            raise RentalConflict('Handover required')
        vehicle = store.vehicles[dispatch.vehicle_id]
        if destination is None:
            ride.rental_return_requested = True
            action = 'RENTAL_RETURN_REQUESTED'
        else:
            if (
                ride.destination is not None
                or ride.rental_return_requested
                or not ride.remaining_at(ctx.now())
                or ctx.link is None
                or not motion.is_ready(vehicle)
                or vehicle.state != VehicleState.WAIT_BOARDING
            ):
                raise RentalConflict('No drive available')
            if (
                destination == ride.pickup
                or ctx.routes.between(ride.pickup, destination) is None
            ):
                raise InvalidRide('Choose a reachable different stop')
            ride.destination = destination
            action = 'RENTAL_DESTINATION_SET'
        ctx.event(
            action,
            f'{action}-{dispatch.id}',
            request_id=request_id,
            vehicle_id=vehicle.id,
            dispatch_id=dispatch.id,
            details={'destination': ride.destination},
        )
        if destination is not None:
            motion.resume(ctx, vehicle)
    ctx.flush()
