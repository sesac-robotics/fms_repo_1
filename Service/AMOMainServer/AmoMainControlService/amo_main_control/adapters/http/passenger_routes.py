"""Passenger-facing compatibility with the Android client at f73221a."""

from dataclasses import dataclass
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import AwareDatetime, BaseModel, Field, StrictInt, field_validator

from amo_main_control.adapters.http.staff_routes import LoginBody
from amo_main_control.application.auth import Account, AuthError, AuthService, Principal
from amo_main_control.application.passenger_trip import PassengerTrip
from amo_main_control.application.rental_actions import change_rental
from amo_main_control.application.ride_service import RideService
from amo_main_control.application.snapshot_format import utc
from amo_main_control.domain.enums import ServiceType

Stop = Literal['S1', 'S2', 'S3', 'S4']
PASSENGER_ROUTES = (
    ('GET', '/api/health'),
    ('POST', '/api/auth/login'),
    ('GET', '/api/auth/me'),
    ('POST', '/api/auth/logout'),
    ('GET', '/api/me/trips'),
    ('POST', '/api/rides'),
    ('POST', '/api/rides/rental/destination'),
    ('POST', '/api/rides/rental/return'),
)


@dataclass(frozen=True, slots=True)
class PassengerApi:
    """Passenger auth and the active FMS ride service, when available."""

    auth: AuthService
    rides: RideService | None = None


class RentalBody(BaseModel, extra='forbid'):
    requestId: StrictInt = Field(gt=0, lt=2**63)

    @field_validator('requestId', mode='before')
    @classmethod
    def numeric_id(cls, value: Any) -> Any:
        """Accept a positive JSON integer or the decimal ID returned in ride.id."""
        if (
            isinstance(value, str)
            and len(value) <= 19
            and value.isascii()
            and value.isdecimal()
        ):
            return int(value)
        return value


class DestinationBody(RentalBody):
    destination: Stop


class RideBody(BaseModel):
    pickup: Stop
    destination: Stop | None = None
    serviceType: ServiceType = ServiceType.ONE_WAY
    rentalDurationS: StrictInt | None = None
    idempotencyKey: str = Field(min_length=1, max_length=128)
    calledAt: AwareDatetime | None = None


def _profile(account: Account) -> dict[str, str | int | None]:
    return {
        'profileUserId': account.profile_user_id,
        'name': account.name,
        'email': account.email,
        'role': account.role,
    }


def _ride(trip: PassengerTrip) -> dict[str, Any]:
    pose = trip.vehicle_position
    position = None
    if pose is not None:
        position = {
            'mapId': pose.map_id,
            'mapVersion': pose.map_version,
            'xM': pose.x_m,
            'yM': pose.y_m,
            'yawRad': pose.yaw_rad,
            'reportedAt': utc(pose.reported_at),
        }
    return {
        'id': str(trip.id),
        'pickup': trip.pickup,
        'destination': trip.destination,
        'status': trip.status,
        'serviceType': trip.service_type,
        'servicePhase': trip.service_phase,
        'rentalDurationS': trip.rental_duration_s,
        'rentalRemainingS': trip.rental_remaining_s,
        'rentalReturnRequested': trip.rental_return_requested,
        'calledAt': trip.called_at,
        'receivedAt': trip.received_at,
        'vehicleNo': trip.vehicle_no,
        'vehiclePosition': position,
        'remainingDistanceMeters': trip.remaining_distance_m,
        'arrivalEtaS': trip.arrival_eta_s,
        'arrivalTarget': trip.arrival_target,
    }


def passenger_router(api: PassengerApi) -> APIRouter:
    """Expose password sign-in, session handling and supported ride requests."""
    router = APIRouter(prefix='/api')

    def session(
        authorization: Annotated[str, Header()] = '',
    ) -> tuple[Principal, Account]:
        return api.auth.verify_session(authorization)

    Passenger = Annotated[tuple[Principal, Account], Depends(session)]

    def profile_id(who: Passenger) -> int:
        user_id = who[1].profile_user_id
        if user_id is None:
            raise AuthError('passenger profile missing')
        return user_id

    PassengerId = Annotated[int, Depends(profile_id)]

    @router.post('/auth/login')
    def login(body: LoginBody) -> dict[str, Any]:
        signed = api.auth.login(body.email, body.password)
        return {
            'token': signed.token,
            'expiresAt': signed.expires_at,
            'user': _profile(signed.account),
        }

    @router.get('/auth/me')
    def profile(who: Passenger) -> dict[str, Any]:
        return {'user': _profile(who[1])}

    @router.post('/auth/logout', status_code=204)
    def logout(who: Passenger) -> None:
        api.auth.logout(who[0])

    @router.get('/me/trips')
    def trips(user_id: PassengerId) -> dict[str, Any]:
        if api.rides is None:
            raise HTTPException(503, 'VEHICLE_LINK_NOT_READY')
        return {'trips': [_ride(trip) for trip in api.rides.passenger_trips(user_id)]}

    @router.post('/rides', status_code=201)
    def book(body: RideBody, user_id: PassengerId) -> dict[str, Any]:
        if api.rides is None:
            raise HTTPException(503, 'VEHICLE_LINK_NOT_READY')
        request = api.rides.request_ride(
            user_id,
            body.idempotencyKey,
            body.pickup,
            body.destination,
            called_at=body.calledAt,
            service_type=body.serviceType,
            rental_duration_s=body.rentalDurationS,
        )
        return {'ride': _ride(api.rides.passenger_trip(user_id, request.id))}

    def update_rental(
        user_id: int, request_id: int, stop: str | None
    ) -> dict[str, Any]:
        if api.rides is None:
            raise HTTPException(503, 'VEHICLE_LINK_NOT_READY')
        change_rental(api.rides.ctx, user_id, request_id, stop)
        return {'ride': _ride(api.rides.passenger_trip(user_id, request_id))}

    @router.post('/rides/rental/destination')
    def destination(body: DestinationBody, user_id: PassengerId) -> dict[str, Any]:
        return update_rental(user_id, body.requestId, body.destination)

    @router.post('/rides/rental/return')
    def request_return(body: RentalBody, user_id: PassengerId) -> dict[str, Any]:
        return update_rental(user_id, body.requestId, None)

    return router
