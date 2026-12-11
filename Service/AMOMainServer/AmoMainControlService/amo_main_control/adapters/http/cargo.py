"""Internal IF-13 observations, isolated from passenger and staff credentials."""

from datetime import UTC
from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict

from amo_main_control.adapters.http.vision import Id, Key
from amo_main_control.application.cargo_service import CargoObservation, confirm
from amo_main_control.application.context import FmsContext
from amo_main_control.domain.cargo import CargoStep


class CargoCheck(BaseModel):
    """One observed handoff for a registered cart on an active assignment."""

    model_config = ConfigDict(extra='forbid')
    vehicleId: Id
    dispatchId: Id
    cartId: Key
    place: Key
    step: CargoStep
    observationKey: Key
    observedAt: AwareDatetime


def cargo_router(ctx: FmsContext, key: str) -> APIRouter:
    """Receive trusted reports. Require a private printable ASCII key of 32+ bytes."""
    if (
        len(key) < 32
        or not key.isascii()
        or not key.isprintable()
        or key.strip() != key
    ):
        raise ValueError('Invalid internal Cargo key')
    if ctx.settings.simulated_services:
        raise ValueError('Cannot mix scripted and external cargo observations')
    router = APIRouter()

    @router.post('/internal/cargo/observations', status_code=204)
    def receive(
        body: CargoCheck, x_amo_cargo_key: Annotated[str, Header()] = ''
    ) -> Response:
        if not compare_digest(x_amo_cargo_key.encode(), key.encode()):
            raise HTTPException(401, 'UNAUTHORIZED')
        observed = CargoObservation(
            body.vehicleId,
            body.dispatchId,
            body.cartId,
            body.place,
            body.step,
            body.observedAt.astimezone(UTC),
            body.observationKey,
        )
        if not confirm(ctx, observed):
            raise HTTPException(409, 'CARGO_CHECK_REJECTED')
        return Response(status_code=204)

    return router
