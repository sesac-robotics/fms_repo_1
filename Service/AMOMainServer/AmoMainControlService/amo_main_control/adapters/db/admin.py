"""PostgreSQL membership, audited approvals and menu settings (V4, V18)."""

from psycopg import Connection
from psycopg.rows import dict_row

from amo_main_control.adapters.db.accounts import PgAccounts
from amo_main_control.adapters.db.admin_history import PgHistory
from amo_main_control.application.administration import (
    Conflict,
    Forbidden,
    Row,
    Search,
    approval,
)
from amo_main_control.application.auth import Principal, hash_password

MEMBERS = """
SELECT a.id, a.email, a.name, a.role, a.status,
 EXISTS (SELECT FROM amo_provider_links WHERE account_id=coalesce(a.google_passenger_id,a.id)
         AND issuer='https://accounts.google.com') AS "googleLinked",
 EXISTS (SELECT FROM amo_accounts WHERE google_passenger_id=a.id) AS "hasOperator"
FROM amo_accounts a
"""
MENU = """
SELECT key,label_ko AS "labelKo",label_en AS "labelEn",label_zh AS "labelZh",visible,position
FROM amo_menu ORDER BY position,key
"""


def _locked(conn: Connection, actor: Principal, target: int) -> Row:
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            MEMBERS + ' WHERE a.id IN (%s,%s) ORDER BY a.id FOR UPDATE OF a',
            (actor.account_id, target),
        )
        members = {r['id']: r for r in rows}
    current = members[actor.account_id]
    if current['role'] != 'ADMIN' or current['status'] != 'ACTIVE':
        raise Forbidden
    if target not in members:
        raise Conflict
    return members[target]


def _audit(conn: Connection, actor: Principal, target: int | None, action: str) -> None:
    conn.execute(
        'INSERT INTO amo_admin_audit(actor_id,member_id,action) VALUES (%s,%s,%s)',
        (actor.account_id, target, action),
    )


class PgAdministration(PgHistory):
    """Reuse the staff account pool. No web client has database access."""

    def __init__(self, accounts: PgAccounts) -> None:
        self.accounts = accounts

    def register(self, email: str, name: str, password: str) -> Row:
        digest = hash_password(password)
        with self.accounts.transaction() as conn:
            account_id = conn.execute(
                """
                INSERT INTO amo_accounts(email,name,password_hash,role,status)
                VALUES (%s,%s,%s,'OPERATOR','PENDING') RETURNING id
            """,
                (email, name, digest),
            ).fetchone()[0]
        return self.member(account_id)

    def member(self, account_id: int) -> Row:
        with (
            self.accounts.transaction() as conn,
            conn.cursor(row_factory=dict_row) as cur,
        ):
            row = cur.execute(MEMBERS + ' WHERE a.id=%s', (account_id,)).fetchone()
            if row is None:
                raise Conflict
            return row

    def members(self, query: Search, newest: bool) -> list[Row]:
        order = 'a.created_at DESC,a.id DESC' if newest else 'lower(a.name),a.id'
        sql = (
            MEMBERS
            + """
        WHERE strpos(lower(concat_ws(' ',a.id,a.name,a.email,a.role,a.status)),lower(%s))>0
        ORDER BY """
            + order
            + ' LIMIT %s OFFSET %s'
        )
        with (
            self.accounts.transaction() as conn,
            conn.cursor(row_factory=dict_row) as cur,
        ):
            return cur.execute(sql, (query.q, query.limit + 1, query.offset)).fetchall()

    def approve(
        self, actor: Principal, target: int, approved: bool, role: str | None
    ) -> None:
        with self.accounts.transaction() as conn:
            member = _locked(conn, actor, target)
            status, role = approval(actor, member, approved, role)
            conn.execute(
                'UPDATE amo_accounts SET status=%s,role=%s WHERE id=%s',
                (status, role, target),
            )
            conn.execute(
                'UPDATE amo_sessions SET revoked_at=now() WHERE account_id=%s AND revoked_at IS NULL',
                (target,),
            )
            _audit(conn, actor, target, f'{status} {role}')

    def operator(self, actor: Principal, target: int) -> Row:
        """Grant a linked passenger a separate, passwordless operating account."""
        with self.accounts.transaction() as conn:
            m = _locked(conn, actor, target)
            if (
                m['role'] != 'PASSENGER'
                or not m['googleLinked']
                or m['status'] != 'ACTIVE'
            ):
                raise Conflict
            account_id = conn.execute(
                """
                INSERT INTO amo_accounts(email,name,role,status,google_passenger_id)
                VALUES (%s,%s,'OPERATOR','ACTIVE',%s) RETURNING id
            """,
                (m['email'], m['name'], target),
            ).fetchone()[0]
            _audit(conn, actor, target, 'GOOGLE_OPERATOR_GRANTED')
        return self.member(account_id)

    def menu(self) -> list[Row]:
        with (
            self.accounts.transaction() as conn,
            conn.cursor(row_factory=dict_row) as cur,
        ):
            return cur.execute(MENU).fetchall()

    def update_menu(self, actor: Principal, item: Row) -> None:
        with self.accounts.transaction() as conn:
            _locked(conn, actor, actor.account_id)
            updated = conn.execute(
                """
                UPDATE amo_menu SET label_ko=%(labelKo)s,label_en=%(labelEn)s,
                    label_zh=%(labelZh)s,visible=%(visible)s,position=%(position)s
                WHERE key=%(key)s
            """,
                item,
            )
            if not updated.rowcount:
                raise Conflict
            _audit(conn, actor, None, 'MENU_UPDATED ' + item['key'])
