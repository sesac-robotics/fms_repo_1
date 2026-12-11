"""Internal IF-09 endpoint. Credentials are independent of both client APIs."""

from datetime import UTC
from secrets import compare_digest
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt

from amo_main_control.application.perception_service import (
    CheckRejected,
    Observation,
    PerceptionService,
)
from amo_main_control.domain.enums import CheckKind, CheckResult

Key = Annotated[str, Field(min_length=1, max_length=96, pattern=r'^[A-Za-z0-9._:-]+$')]
Id = Annotated[StrictInt, Field(gt=0, lt=2**63)]


class PassengerCheck(BaseModel):
    """A frame and judgement tied to the expected passenger, trip and vehicle."""

    model_config = ConfigDict(extra='forbid')
    kind: Literal['BOARDING']
    vehicleId: Id
    tripId: Id
    profileUserId: Id
    checkKind: CheckKind
    result: CheckResult
    resultKey: Key
    observationKey: Key
    observedAt: AwareDatetime
    checkedAt: AwareDatetime


def vision_router(service: PerceptionService, key: str) -> APIRouter:
    """Build an internal-only router. Supply a private ASCII key of 32+ bytes."""
    if (
        len(key) < 32
        or not key.isascii()
        or not key.isprintable()
        or key.strip() != key
    ):
        raise ValueError('Invalid internal Vision key')
    router = APIRouter()

    @router.post('/internal/vision/observations', status_code=204)
    def receive(
        body: PassengerCheck, x_amo_vision_key: Annotated[str, Header()] = ''
    ) -> Response:
        if not compare_digest(x_amo_vision_key.encode(), key.encode()):
            raise HTTPException(401, 'UNAUTHORIZED')
        evidence = Observation(
            body.observationKey,
            body.observedAt.astimezone(UTC),
            body.checkedAt.astimezone(UTC),
            body.profileUserId,
        )
        try:
            service.on_passenger_check(
                body.tripId,
                body.vehicleId,
                body.checkKind,
                body.result,
                body.resultKey,
                observation=evidence,
            )
        except CheckRejected as error:
            raise HTTPException(409, 'CHECK_REJECTED') from error
        return Response(status_code=204)

    return router
