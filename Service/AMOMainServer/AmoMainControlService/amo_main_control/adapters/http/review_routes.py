"""Private, in-memory training runs. No vehicle, booking or payment adapter is used."""

from datetime import UTC, datetime
from threading import Lock
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from amo_main_control.application.administration import Conflict, Row, require_admin
from amo_main_control.application.auth import AuthService
from amo_main_control.domain import review

_MAX_RUNS = 25


class Start(BaseModel):
    id: UUID
    plan: str


class Action(BaseModel):
    manual: bool = False


class Counts(BaseModel):
    runs: int
    steps: int


def _counts(history: dict[str, Row]) -> Row:
    return dict(
        runs=len(history), steps=sum(len(r['events']) for r in history.values())
    )


def _get(history: dict[str, Row], id: UUID) -> Row:
    run = history.get(str(id))
    if not run:
        raise HTTPException(404, 'RUN_NOT_FOUND')
    return run


def review_router(auth: AuthService) -> APIRouter:
    """Attach only to a simulated staff API. Histories expire at process exit."""
    router = APIRouter(prefix='/api/admin/demo/scenarios')
    histories: dict[int, dict[str, Row]] = {}
    lock = Lock()

    def owner(authorization: Annotated[str, Header()] = '') -> int:
        actor = auth.verify(authorization)
        require_admin(actor)
        return actor.account_id

    Owner = Annotated[int, Depends(owner)]

    @router.get('')
    def catalog(who: Owner) -> Row:
        with lock:
            history = histories.get(who, {})
            latest = next(reversed(history.values()), None)
            return dict(plans=review.plans(), latest=latest, history=_counts(history))

    @router.post('/runs')
    def begin(body: Start, who: Owner) -> Row:
        with lock:
            history = histories.setdefault(who, {})
            key = str(body.id)
            if key not in history:
                if len(history) >= _MAX_RUNS:
                    raise HTTPException(409, 'REVIEW_HISTORY_FULL')
                try:
                    history[key] = review.start(key, body.plan)
                except ValueError as error:
                    raise Conflict from error
            elif history[key]['plan'] != body.plan:
                raise Conflict
            return history[key]

    @router.get('/runs/{id}')
    def get(id: UUID, who: Owner) -> Row:
        with lock:
            return _get(histories.get(who, {}), id)

    @router.post('/runs/{id}/steps/{step}')
    def advance(id: UUID, step: str, body: Action, who: Owner) -> Row:
        with lock:
            history = histories.get(who, {})
            run = _get(history, id)
            if run['closed']:
                raise Conflict
            try:
                history[str(id)] = review.advance(
                    run, step, body.manual, datetime.now(UTC).isoformat()
                )
            except ValueError as error:
                raise Conflict from error
            return history[str(id)]

    @router.post('/runs/{id}/reset')
    def close(id: UUID, who: Owner) -> Row:
        with lock:
            history = histories.get(who, {})
            run = _get(history, id)
            history[str(id)] = {
                **run,
                'closed': True,
                'nextStep': None,
                'availableSteps': [],
            }
            return history[str(id)]

    @router.get('/history')
    def history(who: Owner) -> Row:
        with lock:
            return dict(runs=list(reversed(histories.get(who, {}).values())))

    @router.post('/history/reset')
    def clear(body: Counts, who: Owner) -> Row:
        with lock:
            if body.model_dump() != _counts(histories.get(who, {})):
                raise Conflict
            histories.pop(who, None)
            return _counts({})

    return router
