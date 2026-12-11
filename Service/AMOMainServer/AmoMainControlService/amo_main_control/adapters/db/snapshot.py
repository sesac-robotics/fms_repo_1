"""Operations snapshot for the PyQt FMS, read from PostgreSQL.

Keys follow the client's parser (amo_fms/models.py at f73221a), plus
`needsOperator` per vehicle. Reads use a pool, so they never wait for the FMS.
"""

from __future__ import annotations

from types import TracebackType
from typing import Any

import psycopg
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from amo_main_control.adapters.db.operations_sql import (
    COMMANDS,
    EVENTS,
    REQUESTS,
    VEHICLES,
)
from amo_main_control.application.ports import SnapshotUnavailable
from amo_main_control.application.snapshot_format import (
    COMMAND_LIMIT,
    LIMIT,
    bay_row,
    command_row,
    request_row,
    utc,
)
from amo_main_control.domain import dispatch_policy as policy
from amo_main_control.domain.enums import VehicleState


def _configure(conn: psycopg.Connection[Any]) -> None:
    conn.read_only = True
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ  # One moment.
    conn.row_factory = dict_row


class PgOperations:
    """Callable that returns the snapshot. Use as a context manager."""

    def __init__(self, dsn: str, timeout_s: float = 5.0) -> None:
        self._pool = ConnectionPool(
            dsn,
            min_size=1,
            max_size=4,
            timeout=timeout_s,
            open=False,
            check=ConnectionPool.check_connection,
            configure=_configure,
            kwargs={'connect_timeout': 5, 'options': '-c statement_timeout=5000'},
        )

    def __enter__(self) -> PgOperations:
        self._pool.open()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._pool.close()

    def __call__(self) -> dict[str, Any]:
        try:
            with self._pool.connection() as conn:
                vehicles = [_vehicle(r) for r in conn.execute(VEHICLES)]
                states = {v['vehicleNo']: v['status'] for v in vehicles}
                return {
                    'vehicles': vehicles,
                    'requests': [
                        request_row(**r, vehicle_state=states.get(r['vehicle_no']))
                        for r in conn.execute(REQUESTS, (LIMIT,))
                    ],
                    'events': [event_row(r) for r in conn.execute(EVENTS, (LIMIT,))],
                    'commands': [
                        command_row(*r.values())
                        for r in conn.execute(COMMANDS, (COMMAND_LIMIT,))
                    ],
                    'signals': [
                        _signal(r)
                        for r in conn.execute(
                            'SELECT * FROM signal_latest ORDER BY signal_id'
                        )
                    ],
                }
        except (psycopg.Error, PoolTimeout) as error:
            raise SnapshotUnavailable(str(error)) from error


def _vehicle(row: DictRow) -> dict[str, Any]:
    fms = row['fms'] or {}  # None until the vehicle first registers.
    return {
        'id': row['id'],
        'vehicleNo': row['vehicle_no'],
        'status': row['state_to'] or 'UNKNOWN',
        'stateSince': utc(row['state_since']),
        'reportedState': fms.get('reportedState') if row['received_at'] else None,
        'positionAt': utc(row['received_at']),
        'bay': bay_row(
            row['place_key'],
            row['reason_code'],
            row['bay_status'],
            row['allocated_at'],
            row['entered_at'],
        ),
        'batteryPercent': row['battery_pct'],
        # The schema persists the percentage only, without ADC or filter history.
        'batteryVoltageV': None,
        'batteryLevel': None,
        'connection': fms.get('connection', 'UNKNOWN'),
        # 'NONE' while stopped: the vehicle stopped without giving a reason.
        'stopReason': fms['stopReason'] if fms.get('stopped') else None,
        'xM': row['x_m'],
        'yM': row['y_m'],
        'yawRad': row['yaw_rad'],
        'speedMps': row['speed_mps'],
        'dispatchEnabled': row['dispatch_enabled'],
        'needsOperator': fms.get('awaitingRestart', False),
        'lastReportAt': utc(row['last_report_at']),
        'unavailableReason': _unavailable(row, fms),
    }


def _unavailable(row: DictRow, fms: dict[str, Any]) -> str | None:
    if not fms:
        return 'NOT_REGISTERED'
    candidate = policy.Candidate(
        vehicle_id=row['id'],
        state=VehicleState(row['state_to'] or VehicleState.CHARGING),
        dispatch_enabled=row['dispatch_enabled'],
        connected=fms.get('connection') == 'CONNECTED',
        paused=bool(
            fms.get('awaitingRestart')
            or fms.get('stopped')
            or row['place_key'] is not None
        ),
        has_open_dispatch=row['busy'],
        battery_percent=row['battery_pct'],
        pickup_eta_s=None,
    )
    return policy.unavailable_reason(candidate, policy.EnergyRule())


def event_row(row: DictRow) -> dict[str, Any]:
    return {
        'id': row['id'],
        'time': utc(row['received_at']),
        'type': row['event_type'],
        'vehicle': row['vehicle_no'],
        'detail': row['detail'],
        'requestId': row['request_id'],
    }


def _signal(row: DictRow) -> dict[str, Any]:
    return {
        'receivedAt': utc(row['received_at']),
        'state': {
            'signalId': row['signal_id'],
            'seq': row['device_seq'],
            'phase': row['phase'],
            'mode': row['mode'],
            'holdTarget': row['hold_target'],
            'remainingMs': row['remaining_ms'],
            'uptimeMs': row['device_uptime_ms'],
            'plan': {
                'northGreenMs': row['north_green_ms'],
                'eastGreenMs': row['east_green_ms'],
                'yellowMs': row['yellow_ms'],
                'allRedMs': row['all_red_ms'],
                'eastYellowMs': row['east_yellow_ms'],
                'partnerEastMs': row['partner_east_ms'],
            },
            'planPending': row['plan_pending'],
            'lastCommand': row['last_command'],
            'commandResult': row['command_result'],
        },
    }
