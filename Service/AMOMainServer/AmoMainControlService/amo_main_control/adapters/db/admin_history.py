"""Read paged staff history and bounded, frame-checked telemetry from PostgreSQL."""

from collections.abc import Callable
from typing import Any

from psycopg.rows import dict_row

from amo_main_control.adapters.db.accounts import PgAccounts
from amo_main_control.adapters.db.operations_sql import (
    COMMAND_SELECT,
    EVENT_SELECT,
    REQUEST_SELECT,
)
from amo_main_control.adapters.db.snapshot import event_row
from amo_main_control.application.administration import Row, Search
from amo_main_control.application.snapshot_format import command_row, request_row

_AUDIT = """
SELECT h.id, h.occurred_at AS time, actor.name AS actor, member.name AS member, h.action
FROM amo_admin_audit h JOIN amo_accounts actor ON actor.id=h.actor_id
LEFT JOIN amo_accounts member ON member.id=h.member_id
"""
_TRIALS = """
SELECT id,name,recorded_at AS "recordedAt",passed,total,latency_ms AS "latencyMs"
FROM amo_trial_history
"""
_VISION = """
SELECT l.received_at AS "receivedAt", json_build_object(
    'vehicleNo',v.vehicle_no,'source',l.source,'frameId',l.frame_id,
    'capturedAt',l.captured_at,'outcome',l.outcome,'label',l.label,
    'confidence',l.confidence) AS observation
FROM vision_latest l JOIN vehicles v ON v.id=l.vehicle_id
ORDER BY l.received_at DESC LIMIT 100
"""
_TRACE = """
SELECT t.dispatch_id,t.source_epoch,t.x_m,t.y_m FROM telemetry_samples t
JOIN dispatches d ON d.id=t.dispatch_id AND d.vehicle_id=t.vehicle_id
JOIN service_requests r ON r.id=d.request_id
JOIN places p ON p.id=r.pickup_place_id
WHERE d.request_id=%s AND coalesce(t.map_version_id,p.map_version_id)=p.map_version_id
  AND t.x_m IS NOT NULL AND t.y_m IS NOT NULL
ORDER BY t.received_at,t.id LIMIT 2001
"""


def _request(row: Row) -> Row:
    return request_row(**row)


def _command(row: Row) -> Row:
    return command_row(*row.values())


# Only these constant projections and timestamp columns enter the SQL text.
_SOURCES: dict[str, tuple[str, str, Callable[[Row], Row]]] = {
    'requests': (REQUEST_SELECT, 'received_at', _request),
    'trip-history': (REQUEST_SELECT, 'received_at', _request),
    'events': (EVENT_SELECT, 'received_at', event_row),
    'commands': (COMMAND_SELECT, 'issued_at', _command),
    'audit': (_AUDIT, 'time', dict),
    'test-history': (_TRIALS, '"recordedAt"', dict),
}


class PgHistory:
    """A consistent count and page per read. Text and date inputs are parameters."""

    accounts: PgAccounts

    def history(self, kind: str, query: Search) -> Row:
        source, stamp, serialize = _SOURCES[kind]
        filters = []
        params: list[Any] = []
        if query.q:
            filters.append('strpos(lower(row_to_json(t)::text),lower(%s))>0')
            params.append(query.q)
        if query.service and kind in ('requests', 'trip-history'):
            filters.append('service_type=%s')
            params.append(query.service)
        if query.start:
            filters.append(f'{stamp}>=%s')
            params.append(query.start)
        if query.end:
            filters.append(f'{stamp}<%s')
            params.append(query.end)
        sql = f' FROM ({source}) t'
        if filters:
            sql += ' WHERE ' + ' AND '.join(filters)
        with (
            self.accounts.transaction() as conn,
            conn.cursor(row_factory=dict_row) as cur,
        ):
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            total = conn.execute('SELECT count(*)' + sql, params).fetchone()[0]
            rows = cur.execute(
                'SELECT *' + sql + f' ORDER BY {stamp} DESC,id DESC LIMIT %s OFFSET %s',
                [*params, query.limit, query.offset],
            )
            return {'rows': [serialize(r) for r in rows], 'matching': total}

    def overview(self) -> Row:
        with (
            self.accounts.transaction() as conn,
            conn.cursor(row_factory=dict_row) as cur,
        ):
            tests = cur.execute(
                'SELECT name,passed,total,latency_ms AS "latencyMs" FROM amo_test_results ORDER BY name LIMIT 100'
            ).fetchall()
            return {
                'demo': False,
                'tests': tests,
                'vision': cur.execute(_VISION).fetchall(),
            }

    def route(self, request_id: int) -> Row:
        with (
            self.accounts.transaction() as conn,
            conn.cursor(row_factory=dict_row) as cur,
        ):
            info = cur.execute(
                """
                SELECT m.frame_id AS "frameId",m.version_key AS "mapVersion"
                FROM service_requests r JOIN places p ON p.id=r.pickup_place_id
                JOIN map_versions m ON m.id=p.map_version_id WHERE r.id=%s
            """,
                (request_id,),
            ).fetchone()
            if info is None:
                raise LookupError
            events = cur.execute(
                'SELECT * FROM ('
                + EVENT_SELECT
                + ') e WHERE request_id=%s ORDER BY received_at,id LIMIT 101',
                (request_id,),
            ).fetchall()
            samples = cur.execute(_TRACE, (request_id,)).fetchall()
        segments: list[list[Row]] = []
        last = None
        for row in samples[:2000]:
            key = (row['dispatch_id'], row['source_epoch'])
            if key != last:
                segments.append([])
                last = key
            segments[-1].append({'xM': row['x_m'], 'yM': row['y_m']})
        return {
            **info,
            'requestId': request_id,
            'segments': segments,
            'events': [event_row(e) for e in events[:100]],
            'truncated': len(samples) > 2000 or len(events) > 100,
        }
