"""Shared parts of the services and the rule "record first, send after commit".

Services call `issue()` inside a transaction; the command is stored as ISSUED and
queued. `flush()` sends the queue after the transaction ends, so a command is
never on the wire without a record (Main Control Python 설계, section 3).
Commands leave in commit order: one send lock covers taking and sending.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from amo_main_control.application.messages import VehicleCommand
from amo_main_control.application.ports import RouteEstimator, VehicleCommandPort
from amo_main_control.application.records import Command, Event, Vehicle
from amo_main_control.application.store import Store
from amo_main_control.domain.dispatch_policy import EnergyRule
from amo_main_control.domain.enums import CommandStatus, CommandType

OPEN_COMMAND = (CommandStatus.ISSUED, CommandStatus.ACCEPTED)


@dataclass(frozen=True, slots=True)
class FmsSettings:
    depot_place_key: str = 'DEPOT'
    command_valid_s: float = 30.0
    ack_timeout_s: float = 5.0  # ISSUED with no answer this long -> lost.
    link_timeout_s: float = 10.0  # Short Wi-Fi drops do not move the ride.
    state_mismatch_s: float = 5.0
    energy: EnergyRule = field(default_factory=EnergyRule)
    bays: frozenset[tuple[str, str]] = frozenset()  # (place key, PARK or CHARGE)
    simulated_services: bool = False  # Script handovers only with mock vehicles.
    redispatch_on_return: bool = True  # Dedicated charging runs must reach the bay.


class FmsContext:
    def __init__(
        self,
        store: Store,
        link: VehicleCommandPort | None,
        routes: RouteEstimator,
        now: Callable[[], datetime],
        settings: FmsSettings | None = None,
    ) -> None:
        self.store = store
        self.link = link
        self.routes = routes
        self.now = now
        self.settings = settings or FmsSettings()
        self._outbox: list[VehicleCommand] = []
        self._send_lock = threading.RLock()
        # Called after the transaction with a drive the vehicle will not do.
        self.on_drive_failed: Callable[[Command, str], None] | None = None

    def issue(
        self,
        vehicle: Vehicle,
        dispatch_id: int,
        command_type: CommandType,
        **params: str,
    ) -> Command:
        """Record a command (call inside a transaction) and queue it for sending.

        A new MOVE_TO replaces the vehicle's earlier open ones (the vehicle
        preempts its drive), so those are closed as EXPIRED / SUPERSEDED.
        """
        if self.link is None:
            raise RuntimeError('No vehicle link')
        now = self.now()
        if command_type is CommandType.MOVE_TO:
            for old in self.store.commands.values():
                if (
                    old.vehicle_id == vehicle.id
                    and old.type is CommandType.MOVE_TO
                    and old.status in OPEN_COMMAND
                ):
                    old.status, old.settled_at = CommandStatus.EXPIRED, now
                    old.outcome = 'SUPERSEDED'
        command = Command(
            id=self.store.next_id(),
            vehicle_id=vehicle.id,
            dispatch_id=dispatch_id,
            type=command_type,
            params=dict(params),
            epoch=vehicle.epoch,
            issued_at=now,
            valid_until=now + timedelta(seconds=self.settings.command_valid_s),
        )
        self.store.commands[command.id] = command
        self._outbox.append(
            VehicleCommand(
                command_id=command.id,
                vehicle_id=vehicle.id,
                dispatch_id=dispatch_id,
                epoch=vehicle.epoch,
                type=command_type,
                target_kind=params.get('target_kind', ''),
                target_place_key=params.get('target_place_key', ''),
                wait_mode=params.get('wait_mode', ''),
                reason_code=params.get('reason_code', ''),
                valid_until=command.valid_until,
            )
        )
        return command

    def event(self, event_type: str, key: str, **fields) -> Event:
        """Record a Main Control event (call inside a transaction)."""
        event = Event(
            producer='MAIN_CONTROL',
            event_key=key,
            type=event_type,
            received_at=self.now(),
            **fields,
        )
        self.store.add_event(event)
        return event

    def fail_command(self, command: Command, outcome: str, **details) -> None:
        """Close a command the vehicle will not run (inside a transaction)."""
        command.status, command.settled_at = CommandStatus.FAILED, self.now()
        command.outcome = outcome
        self.event(
            f'COMMAND_{outcome}',
            f'{outcome.lower()}-{command.id}',
            vehicle_id=command.vehicle_id,
            command_id=command.id,
            details=details,
        )

    def flush(self) -> None:
        """Send queued commands in commit order. Call after the transaction.

        A command that cannot be sent is marked FAILED (SEND_FAILED) and passed
        to `on_drive_failed`, so the ride is not left waiting on it.
        """
        if self.link is None:
            return
        failed: list[Command] = []
        with self._send_lock:
            # The store lock keeps another thread's uncommitted commands queued.
            with self.store.transaction() as store:
                queued, self._outbox = self._outbox, []
                # A command whose transaction failed has no record: never send it.
                outbox = [m for m in queued if m.command_id in store.commands]
            for message in outbox:
                try:
                    self.link.send(message)
                except Exception as error:  # noqa: BLE001 - any transport failure
                    with self.store.transaction() as store:
                        command = store.commands[message.command_id]
                        self.fail_command(command, 'SEND_FAILED', error=repr(error))
                    failed.append(command)
        for command in failed:
            if self.on_drive_failed is not None:
                self.on_drive_failed(command, 'SEND_FAILED')
