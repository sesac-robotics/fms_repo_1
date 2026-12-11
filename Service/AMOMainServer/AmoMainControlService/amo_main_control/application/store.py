"""In-memory store with the same uniqueness rules as the DB.

Replaced by the PostgreSQL adapter in a later stage. One lock guards every
change, like a DB transaction (ROS callbacks and HTTP handlers share it).
"""

from __future__ import annotations

import itertools
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from amo_main_control.application.records import (
    Command,
    Dispatch,
    Event,
    RideRequest,
    Vehicle,
)
from amo_main_control.domain.enums import CommandStatus, DispatchStatus
from amo_main_control.domain.facility import Allocation


class Store:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self.vehicles: dict[int, Vehicle] = {}
        self.requests: dict[int, RideRequest] = {}
        self.dispatches: dict[int, Dispatch] = {}
        self.commands: dict[int, Command] = {}
        self.allocations: dict[int, Allocation] = {}
        self.events: list[Event] = []
        self.event_keys: set[tuple[str, str]] = set()

    @contextmanager
    def transaction(self) -> Iterator[Store]:
        with self._lock:
            yield self

    @contextmanager
    def read_live(self) -> Iterator[Store]:
        """Inspect live records under the writer lock without opening a DB transaction."""
        with self._lock:
            yield self

    def current_use(self, vehicle_id: int) -> Allocation | None:
        """An open facility use blocks dispatch until the sensor confirms release."""
        return next(
            (
                a
                for a in self.allocations.values()
                if a.vehicle_id == vehicle_id and a.released is None
            ),
            None,
        )

    def next_id(self) -> int:
        return next(self._ids)

    def event_details(self, key: str) -> dict | None:
        """Return the previous Main Control evidence for a retry, if recorded."""
        return next(
            (
                e.details
                for e in reversed(self.events)
                if e.producer == 'MAIN_CONTROL' and e.event_key == key
            ),
            None,
        )

    def add_event(self, event: Event) -> bool:
        """Store an event once per (producer, event_key); False if seen before."""
        key = (event.producer, event.event_key)
        if key in self.event_keys:
            return False
        self.event_keys.add(key)
        self.events.append(event)
        return True

    def vehicle_by_no(self, vehicle_no: str) -> Vehicle | None:
        return next(
            (v for v in self.vehicles.values() if v.vehicle_no == vehicle_no), None
        )

    def open_dispatch_of_vehicle(self, vehicle_id: int) -> Dispatch | None:
        return next(
            (
                d
                for d in self.dispatches.values()
                if d.vehicle_id == vehicle_id and d.status is DispatchStatus.ASSIGNED
            ),
            None,
        )

    def open_dispatch_of_request(self, request_id: int) -> Dispatch | None:
        return next(
            (
                d
                for d in self.dispatches.values()
                if d.request_id == request_id and d.status is DispatchStatus.ASSIGNED
            ),
            None,
        )

    def open_command_ids(self, vehicle_id: int, epoch: str) -> frozenset[int]:
        open_states = {CommandStatus.ISSUED, CommandStatus.ACCEPTED}
        return frozenset(
            c.id
            for c in self.commands.values()
            if c.vehicle_id == vehicle_id
            and c.epoch == epoch
            and c.status in open_states
        )
