"""Persist IF-11 telemetry and operator requests using a caller-owned connection."""

from datetime import datetime
from typing import Annotated, Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from amo_main_control.adapters.db.rows import Connection
from amo_main_control.domain.signals import check_plan

Counter = Annotated[int, Field(ge=0, le=2**32 - 1)]


class BoardState(BaseModel):
    """SignalKit JSON as published by the board. Durations are milliseconds."""

    model_config = ConfigDict(strict=True, extra='forbid')
    signalId: str = Field(pattern=r'^SIG-0[1-4]$')
    seq: Counter
    phase: Literal[
        'NORTH_GREEN', 'NORTH_YELLOW', 'EAST_GREEN', 'EAST_YELLOW', 'ALL_RED'
    ]
    mode: Literal['AUTO', 'HOLD']
    holdTarget: Literal['NORTH_GREEN', 'EAST_GREEN', 'ALL_RED'] | None
    remainingMs: int = Field(ge=0, le=2**31 - 1)
    uptimeMs: Counter
    planMs: list[int]
    planPending: bool
    lastCommand: str = Field(max_length=47)
    commandResult: Literal['NONE', 'ACCEPTED', 'REJECTED']


class SignalRecords:
    """Use a dedicated autocommit connection. Serialize writes in the board link."""

    def __init__(self, conn: Connection):
        if not conn.autocommit:
            raise ValueError('Signal records require autocommit')
        self.conn = conn

    def save(self, s: BoardState, received: datetime) -> bool:
        """Save newer samples only. Sequence and uptime resets require review."""
        check_plan(s.planMs)
        columns = (
            'phase',
            'mode',
            'hold_target',
            'remaining_ms',
            'north_green_ms',
            'east_green_ms',
            'yellow_ms',
            'all_red_ms',
            'east_yellow_ms',
            'partner_east_ms',
            'plan_pending',
            'device_seq',
            'device_uptime_ms',
            'last_command',
            'command_result',
            'received_at',
        )
        values = (
            s.phase,
            s.mode,
            s.holdTarget,
            s.remainingMs,
            *s.planMs,
            s.planPending,
            s.seq,
            s.uptimeMs,
            s.lastCommand,
            s.commandResult,
            received,
        )
        names = ', '.join(columns)
        updates = ', '.join(f'{col}=excluded.{col}' for col in columns)
        result = self.conn.execute(
            f"""
            INSERT INTO signal_latest(signal_id,{names}) VALUES (%s,{','.join(['%s'] * len(columns))})
            ON CONFLICT(signal_id) DO UPDATE SET {updates}
            WHERE excluded.device_seq>signal_latest.device_seq
              AND excluded.device_uptime_ms>=signal_latest.device_uptime_ms
            """,
            (s.signalId, *values),
        )
        return result.rowcount == 1

    def request(self, board: str, command: str, account: int, now: datetime) -> int:
        """Record an authorized request before publication."""
        return self.conn.execute(
            """
            INSERT INTO signal_commands(signal_id,command,requested_by,requested_at)
            VALUES (%s,%s,%s,%s) RETURNING id""",
            (board, command, account, now),
        ).fetchone()[0]

    def finish(self, ident: int, result: str, now: datetime) -> None:
        """Record a board response or a local timeout, independently of light output."""
        with self.conn.transaction():
            if result != 'TIMEOUT':
                self.conn.execute(
                    'UPDATE signal_commands SET delivered_at=%s WHERE id=%s',
                    (now, ident),
                )
            self.conn.execute(
                """
                INSERT INTO operation_events(id,producer,event_key,event_type,received_at,details)
                VALUES (nextval('amo_record_id'),'MAIN_CONTROL',%s,%s,%s,%s)""",
                (
                    f'signal-{ident}',
                    'SIGNAL_' + result,
                    now,
                    Jsonb({'signalCommandId': ident}),
                ),
            )
