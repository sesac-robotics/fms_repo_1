"""Staff administration rules and storage contract, shared by both runtimes."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from amo_main_control.application.auth import STAFF_ROLES, Account, Principal

Row = dict[str, Any]


class Conflict(Exception):
    """The proposed account, link or menu change is no longer possible."""


class Forbidden(Exception):
    """Staff cannot administer themselves, passengers or other protected records."""


def require_admin(actor: Principal | Account) -> None:
    """Only administrators may read or change membership and authorization."""
    if actor.role != 'ADMIN':
        raise Forbidden


def approval(
    actor: Principal, member: Row, approved: bool, role: str | None
) -> tuple[str, str]:
    """Choose the next status and staff role without overwriting passenger access."""
    require_admin(actor)
    if actor.account_id == member['id'] or member['role'] not in STAFF_ROLES:
        raise Forbidden
    if role and (role not in STAFF_ROLES or not approved):
        raise Conflict
    return ('ACTIVE' if approved else 'SUSPENDED'), role or member['role']


@dataclass(frozen=True)
class Search:
    """Search one page, using an inclusive start and exclusive end in UTC."""

    q: str
    limit: int
    offset: int
    start: datetime | None
    end: datetime | None
    service: str | None


class Administration(Protocol):
    """Adapters commit each change together with its audit and session effects."""

    def register(self, email: str, name: str, password: str) -> Row: ...
    def member(self, account_id: int) -> Row: ...
    def members(self, query: Search, newest: bool) -> list[Row]: ...
    def approve(
        self, actor: Principal, target: int, approved: bool, role: str | None
    ) -> None: ...
    def menu(self) -> list[Row]: ...
    def update_menu(self, actor: Principal, item: Row) -> None: ...
    def history(self, kind: str, query: Search) -> Row: ...
    def overview(self) -> Row: ...
    def route(self, request_id: int) -> Row: ...
