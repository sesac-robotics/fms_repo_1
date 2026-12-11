"""Elapsed rental time is supplied by the simulator, independent of UTC telemetry."""

from amo_main_control.application.context import FmsContext
from amo_main_control.domain.enums import DispatchStatus, RequestStatus


def elapse(ctx: FmsContext, seconds: float) -> None:
    """Consume simulated seconds after handover and stop at zero.

    Expiry never implies a safe stop. On arrival, Main Control waits for the
    return and alighting confirmation before releasing the assignment.
    """
    if not ctx.settings.simulated_services or seconds <= 0:
        return
    with ctx.store.transaction() as store:
        for dispatch in store.dispatches.values():
            if dispatch.status is not DispatchStatus.ASSIGNED:
                continue
            ride = store.requests[dispatch.request_id]
            if ride.status != RequestStatus.IN_PROGRESS or not ride.rental_remaining_s:
                continue
            ride.rental_remaining_s = max(0.0, ride.rental_remaining_s - seconds)
            if ride.rental_remaining_s == 0:
                ctx.event(
                    'RENTAL_EXPIRED',
                    f'rental-expired-{dispatch.id}',
                    vehicle_id=dispatch.vehicle_id,
                    dispatch_id=dispatch.id,
                    request_id=ride.id,
                )
