"""Browser administration on the authenticated IF-03 staff listener."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints

from amo_main_control.adapters.db.accounts import PgAccounts
from amo_main_control.adapters.db.admin import PgAdministration
from amo_main_control.adapters.http.staff_routes import StaffApi
from amo_main_control.adapters.mock.admin import DemoAdministration
from amo_main_control.application.administration import (
    Administration,
    Conflict,
    Row,
    Search,
    require_admin,
)
from amo_main_control.application.auth import Principal

Label = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=120, pattern=r'^[^\x00-\x1f]+$'
    ),
]


class Invitation(BaseModel):
    name: Label
    email: str = Field(
        max_length=254, pattern=r'^[^\s@\x00]+@[^\s@\x00]+\.[^\s@\x00]+$'
    )
    password: str = Field(min_length=8, max_length=72)


class Review(BaseModel):
    approved: bool = Field(strict=True)
    role: Literal['ADMIN', 'OPERATOR'] | None = None


class MenuItem(BaseModel):
    key: str
    labelKo: Label
    labelEn: Label
    labelZh: Label
    visible: bool = Field(strict=True)
    position: int = Field(ge=0, le=9999, strict=True)


def _search(
    q: Annotated[str, Query(max_length=120, pattern=r'^[^\x00]*$')] = '',
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10000000)] = 0,
    start: Annotated[datetime | None, Query(alias='from')] = None,
    until: datetime | None = None,
    serviceType: Literal['ONE_WAY', 'RENT', 'CARGO'] | None = None,
) -> Search:
    if any(d and d.tzinfo is None for d in (start, until)) or (
        start and until and start >= until
    ):
        raise HTTPException(422, 'INVALID_DATES')
    return Search(q.strip(), limit, offset, start, until, serviceType)


def admin_router(staff: StaffApi) -> APIRouter:
    """Use the same staff account store and snapshot provider as native FMS."""
    router = APIRouter(prefix='/api')
    accounts = staff.auth.accounts
    demo = not isinstance(accounts, PgAccounts)

    def snapshot() -> Row:
        if staff.operations is None:
            raise HTTPException(503, 'OPERATIONS_NOT_CONFIGURED')
        return staff.operations()

    store: Administration = (
        DemoAdministration(accounts, snapshot) if demo else PgAdministration(accounts)
    )

    def principal(authorization: Annotated[str, Header()] = '') -> Principal:
        return staff.auth.verify(authorization)

    def administrator(who: Annotated[Principal, Depends(principal)]) -> Principal:
        require_admin(who)
        return who

    Staff = Annotated[Principal, Depends(principal)]
    Admin = Annotated[Principal, Depends(administrator)]
    Page = Annotated[Search, Depends(_search)]

    @router.get('/auth/me')
    def me(who: Staff) -> Row:
        return {**store.member(who.account_id), 'demo': demo}

    @router.post('/auth/register/admin', status_code=201)
    def register(body: Invitation) -> Row:
        if len(body.password.encode()) > 72 or not body.password.strip():
            raise HTTPException(422, 'INVALID_PASSWORD')
        return store.register(body.email.lower(), body.name, body.password)

    @router.get('/admin/members/page')
    def members(who: Admin, query: Page, newest: bool = False) -> Row:
        rows = store.members(query, newest)
        return dict(items=rows[: query.limit], hasMore=len(rows) > query.limit)

    @router.put('/admin/members/{target}/approval')
    def review(target: int, body: Review, who: Admin) -> Row:
        store.approve(who, target, body.approved, body.role)
        return store.member(target)

    @router.put('/admin/members/{target}/google-operator')
    def operator(target: int, who: Admin) -> Row:
        if not isinstance(store, PgAdministration):
            raise HTTPException(409, 'LINKED_PASSENGER_REQUIRED')
        return store.operator(who, target)

    @router.get('/menu')
    def menu(who: Staff) -> list[Row]:
        return store.menu()

    @router.get('/admin/menu')
    def settings(who: Admin) -> list[Row]:
        return store.menu()

    @router.put('/admin/menu/{key}')
    def update(key: str, body: MenuItem, who: Admin) -> Row:
        if body.key != key or (key in {'menu', 'settings'} and not body.visible):
            raise Conflict
        item = body.model_dump()
        store.update_menu(who, item)
        return item

    @router.get('/browser/operations')
    def overview(who: Staff) -> Row:
        view = store.overview()
        return view if demo else {**snapshot(), **view}

    @router.get('/operations/{kind}')
    def history(
        kind: Literal[
            'requests', 'trip-history', 'events', 'commands', 'audit', 'test-history'
        ],
        who: Staff,
        query: Page,
    ) -> Row:
        if kind == 'audit':
            require_admin(who)
        return store.history(kind, query)

    @router.get('/operations/requests/{request_id}/route')
    def route(request_id: int, who: Staff) -> Row:
        try:
            return store.route(request_id)
        except LookupError as error:
            raise HTTPException(404, 'NOT_FOUND') from error

    return router
