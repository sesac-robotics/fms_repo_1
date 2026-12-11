"""Passenger projection of one verified owner's request and active assignment."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite

from amo_main_control.application.context import FmsContext
from amo_main_control.application.customer_eta import current_estimate
from amo_main_control.application.records import RideRequest, Vehicle
from amo_main_control.application.service_view import phase, remaining
from amo_main_control.domain.enums import RequestStatus, ServiceType, VehicleState

MAX_POSITION_AGE = timedelta(seconds=3)


@dataclass(frozen=True, slots=True)
class VehiclePosition:
    """Metres in the named shared map, radians and UTC status receipt time."""

    map_id: str
    map_version: str
    x_m: float
    y_m: float
    yaw_rad: float | None
    reported_at: datetime


@dataclass(frozen=True, slots=True)
class PassengerTrip:
    """One ride. Only an active assignment may expose a car or its fresh pose."""

    id: int
    pickup: str
    destination: str | None
    status: RequestStatus
    called_at: datetime | None
    received_at: datetime
    vehicle_no: str | None
    service_type: ServiceType
    service_phase: str
    rental_duration_s: int | None
    rental_remaining_s: int | None
    vehicle_position: VehiclePosition | None = None
    remaining_distance_m: float | None = None
    rental_return_requested: bool = False
    arrival_eta_s: int | None = None
    arrival_target: str | None = None


def project_trip(ctx: FmsContext, request: RideRequest) -> PassengerTrip:
    """Read in the owner's transaction. Never reuse a previous assignment's pose."""
    vehicle = position = None
    if request.status in (RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS):
        dispatch = ctx.store.open_dispatch_of_request(request.id)
        if dispatch is not None:
            vehicle = ctx.store.vehicles.get(dispatch.vehicle_id)
            if vehicle is not None:
                position = _position(ctx, vehicle, dispatch.id)
    distance = None
    if (
        position is not None
        and vehicle is not None
        and request.status == RequestStatus.IN_PROGRESS
        and request.service_type in (ServiceType.ONE_WAY, ServiceType.CARGO)
        and vehicle.state == VehicleState.TO_DEST
        and not vehicle.stopped
        and not vehicle.awaiting_restart
    ):
        sample = vehicle.remaining_distance_m
        if sample is not None and isfinite(sample) and sample >= 0:
            distance = sample
    eta = current_estimate(ctx, vehicle, request) if vehicle and position else None
    return PassengerTrip(
        request.id,
        request.pickup,
        request.visible_destination,
        request.status,
        request.called_at,
        request.received_at,
        vehicle.vehicle_no if vehicle else None,
        request.service_type,
        phase(request.service_type, request.status, vehicle.state if vehicle else None),
        request.rental_duration_s,
        remaining(request.remaining_at(ctx.now())),
        position,
        distance,
        request.rental_return_requested,
        eta.seconds if eta else None,
        eta.target if eta else None,
    )


def _position(
    ctx: FmsContext, car: Vehicle, dispatch_id: int
) -> VehiclePosition | None:
    frame, timestamp = ctx.routes.map_frame, car.position_at
    if (
        not frame
        or not car.connected
        or timestamp is None
        or car.position_dispatch_id != dispatch_id
        or not timedelta(0) <= ctx.now() - timestamp <= MAX_POSITION_AGE
        or not isfinite(car.x_m)
        or not isfinite(car.y_m)
    ):
        return None
    yaw = car.yaw_rad if isfinite(car.yaw_rad) else None
    return VehiclePosition(*frame, car.x_m, car.y_m, yaw, timestamp)
