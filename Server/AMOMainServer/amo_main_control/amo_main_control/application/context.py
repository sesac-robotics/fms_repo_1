"""Shared parts of the services and the rule "record first, send after commit".

Services call `issue()` inside a transaction; the command is stored as ISSUED and
queued. `flush()` sends the queue after the transaction ends, so a command is
never on the wire without a record (Main Control Python 설계, section 3).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from amo_main_control.application.messages import VehicleCommand
from amo_main_control.application.ports import RouteEstimator, VehicleCommandPort
from amo_main_control.application.records import Command, Event, Vehicle
from amo_main_control.application.store import Store
from amo_main_control.domain.dispatch_policy import EnergyRule
from amo_main_control.domain.enums import CommandStatus, CommandType


@dataclass(frozen=True, slots=True)
class FmsSettings:
    depot_place_key: str = 'DEPOT'
    command_valid_s: float = 30.0
    link_timeout_s: float = 3.0
    state_mismatch_s: float = 5.0
    energy: EnergyRule = field(default_factory=EnergyRule)


class FmsContext:
    def __init__(
        self,
        store: Store,
        link: VehicleCommandPort,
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
        self.on_send_failed: Callable[[Command], None] | None = None

    def issue(
        self,
        vehicle: Vehicle,
        dispatch_id: int,
        command_type: CommandType,
        **params: str,
    ) -> Command:
        """Record a command (call inside a transaction) and queue it for sending."""
        now = self.now()
        command = Command(
            id=self.store.next_id(),
            vehicle_id=vehicle.id,
            dispatch_id=dispatch_id,
            type=command_type,
            params=dict(params),
            epoch=vehicle.epoch,
            issued_at=now,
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
                valid_until=now + timedelta(seconds=self.settings.command_valid_s),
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

    def flush(self) -> None:
        """Send queued commands. Call after the transaction has ended.

        A command that cannot be sent is marked FAILED (outcome SEND_FAILED)
        and passed to `on_send_failed`, so the ride is not left ASSIGNED with a
        command the vehicle never got.
        """
        # Taking the store lock means another thread's open transaction cannot
        # have its not-yet-committed commands sent from here.
        with self.store.transaction():
            outbox, self._outbox = self._outbox, []
        for message in outbox:
            try:
                self.link.send(message)
            except Exception as error:  # noqa: BLE001 - any transport failure
                with self.store.transaction() as store:
                    command = store.commands[message.command_id]
                    command.status, command.settled_at = (
                        CommandStatus.FAILED,
                        self.now(),
                    )
                    command.outcome = 'SEND_FAILED'
                    self.event(
                        'COMMAND_SEND_FAILED',
                        f'send-failed-{command.id}',
                        vehicle_id=command.vehicle_id,
                        command_id=command.id,
                        details={'error': repr(error)[:200]},
                    )
                if self.on_send_failed is not None:
                    self.on_send_failed(command)
