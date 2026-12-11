"""Ride requests from the app: accept (idempotent) and cancel before boarding.

Prepayment is not part of this stage: an accepted request counts as paid.
"""

from __future__ import annotations

from datetime import datetime

from amo_main_control.application import motion
from amo_main_control.application.context import FmsContext
from amo_main_control.application.dispatch_service import DispatchService
from amo_main_control.application.passenger_trip import PassengerTrip, project_trip
from amo_main_control.application.records import RideRequest
from amo_main_control.domain import request_state
from amo_main_control.domain.cargo import LOAD, UNLOAD, CargoStep
from amo_main_control.domain.enums import (
    DispatchStatus,
    EndReason,
    RequestStatus,
    ServiceType,
)


class RideError(Exception):
    """Base for errors the HTTP layer maps to a status code."""

    code = 'RIDE_ERROR'


class InvalidRide(RideError):
    code = 'INVALID_RIDE'  # 400


class UnsupportedService(RideError):
    code = 'SERVICE_NOT_AVAILABLE'


class IdempotencyConflict(RideError):
    code = 'IDEMPOTENCY_CONFLICT'  # 409


class NotFound(RideError):
    code = 'NOT_FOUND'  # 404


class AlreadyBoarded(RideError):
    code = 'BOARDED'  # 409


class RideService:
    def __init__(self, ctx: FmsContext, dispatch: DispatchService) -> None:
        self.ctx = ctx
        self.dispatch = dispatch

    def request_ride(
        self,
        user_id: int,
        idempotency_key: str,
        pickup: str,
        destination: str | None = None,
        *,
        service_type: ServiceType = ServiceType.ONE_WAY,
        rental_duration_s: int | None = None,
        called_at: datetime | None = None,
    ) -> RideRequest:
        """Accept an idempotent booking. Only a simulation may script extra services."""
        if service_type is ServiceType.RENT:
            if pickup not in ('S1', 'S2', 'S3', 'S4'):
                raise InvalidRide('Unknown rental stop')
            if destination is not None or rental_duration_s not in (60, 120, 180):
                raise InvalidRide(
                    'A rental requires only pickup and a supported duration'
                )
        elif rental_duration_s is not None:
            raise InvalidRide('Only a rental may specify a duration')
        if (
            not idempotency_key
            or not pickup
            or (not destination and service_type is not ServiceType.RENT)
        ):
            raise InvalidRide('idempotencyKey, pickup and destination are required')
        if pickup == destination:
            raise InvalidRide('pickup and destination must differ')
        if destination and self.ctx.routes.between(pickup, destination) is None:
            raise InvalidRide(f'no route from {pickup} to {destination}')
        if service_type is ServiceType.CARGO:
            route = (
                LOAD,
                pickup,
                destination,
                UNLOAD,
                self.ctx.settings.depot_place_key,
            )
            if any(
                self.ctx.routes.between(a, b) is None
                for a, b in zip(route, route[1:], strict=False)
            ):
                raise InvalidRide('No route for cargo handoff')
        with self.ctx.store.transaction() as store:
            for existing in store.requests.values():
                if (existing.user_id, existing.idempotency_key) != (
                    user_id,
                    idempotency_key,
                ):
                    continue
                if (
                    existing.pickup != pickup
                    or (
                        service_type is not ServiceType.RENT
                        and existing.destination != destination
                    )
                    or existing.service_type is not service_type
                    or existing.rental_duration_s != rental_duration_s
                ):
                    raise IdempotencyConflict('same key, different request')
                return existing
            request = RideRequest(
                id=store.next_id(),
                user_id=user_id,
                idempotency_key=idempotency_key,
                pickup=pickup,
                destination=destination,
                received_at=self.ctx.now(),
                called_at=called_at,
                service_type=service_type,
                rental_duration_s=rental_duration_s,
                cargo_step=CargoStep.LOAD
                if service_type is ServiceType.CARGO
                else None,
            )
            store.requests[request.id] = request
            self.ctx.event(
                'REQUEST_RECEIVED', f'request-{request.id}', request_id=request.id
            )
        self.dispatch.try_dispatch()
        return request

    def passenger_trips(self, user_id: int) -> list[PassengerTrip]:
        """List only this user's requests, newest first."""
        with self.ctx.store.transaction() as store:
            return [
                project_trip(self.ctx, request)
                for request in reversed(list(store.requests.values()))
                if request.user_id == user_id
            ]

    def passenger_trip(self, user_id: int, request_id: int) -> PassengerTrip:
        """Read one trip, raising NotFound for missing and other users' rides."""
        with self.ctx.store.transaction() as store:
            request = store.requests.get(request_id)
            if request is None or request.user_id != user_id:
                raise NotFound(f'request {request_id}')
            return project_trip(self.ctx, request)

    def cancel(self, request_id: int, user_id: int) -> RideRequest:
        ctx = self.ctx
        with ctx.store.transaction() as store:
            request = store.requests.get(request_id)
            if request is None or request.user_id != user_id:
                raise NotFound(f'request {request_id}')
            if not request.managed:
                raise UnsupportedService('Legacy request needs staff review')
            if request.status is RequestStatus.CANCELLED:
                return request
            if request.cargo_step and request.status is RequestStatus.ASSIGNED:
                raise RideError('An assigned cargo cart needs staff recovery')
            if request.status not in request_state.CANCELLABLE:
                raise AlreadyBoarded(f'request {request_id} is {request.status}')
            request.status = request_state.advance(
                request.status, RequestStatus.CANCELLED
            )
            dispatch = store.open_dispatch_of_request(request_id)
            if dispatch is not None:
                dispatch.status = DispatchStatus.CANCELLED
                dispatch.ended_at = ctx.now()
                dispatch.end_reason = EndReason.USER_CANCELLED
                vehicle = store.vehicles[dispatch.vehicle_id]
                # The vehicle may not have started the pickup drive yet (still
                # IDLE here), so override it explicitly instead of from state.
                if motion.has_open_drive(ctx, vehicle, dispatch.id):
                    motion.send_home(ctx, vehicle)
                else:
                    motion.resume(ctx, vehicle)
            ctx.event(
                'REQUEST_CANCELLED', f'cancel-{request_id}', request_id=request_id
            )
        ctx.flush()
        self.dispatch.try_dispatch()  # The freed vehicle may serve someone else.
        return request
