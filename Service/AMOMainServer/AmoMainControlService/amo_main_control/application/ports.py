"""Ports: what the application needs from the outside world."""

from __future__ import annotations

from typing import Any, Protocol

from amo_main_control.application.messages import VehicleCommand


class SnapshotUnavailable(Exception):
    """The operations snapshot cannot be read now (e.g. database down)."""


class OperationsReader(Protocol):
    """The snapshot the PyQt FMS draws; raises SnapshotUnavailable."""

    def __call__(self) -> dict[str, Any]: ...


class VehicleCommandPort(Protocol):
    """IF-04. Implemented by RosVehicleLink and MockVehicleLink."""

    def send(self, command: VehicleCommand) -> None: ...


class RouteEstimator(Protocol):
    """Drive-time estimates on the lane graph, in seconds; None if no route."""

    @property
    def map_frame(self) -> tuple[str, str] | None:
        """Return the shared map ID and version, or None for unregistered coordinates."""
        ...

    def from_pose(self, x_m: float, y_m: float, place_key: str) -> float | None: ...

    def between(self, from_key: str, to_key: str) -> float | None: ...
