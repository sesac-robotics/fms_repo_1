"""Read-only operations requests over the FMS TCP connection."""

from __future__ import annotations

import json
from typing import Any

from PyQt6.QtCore import QObject, pyqtSignal

from .control_tcp import MAX_FRAME_BYTES as MAX_FRAME_BYTES
from .control_tcp import ControlTcpExchange, control_request, control_response
from .models import object_value


def snapshot_request(token: str) -> bytes:
    """Encode the FMS snapshot request using its required bearer token."""
    if not token:
        raise ValueError('Missing bearer token.')
    return control_request('GET', '/api/operations', token)


def snapshot_response(frame: bytes) -> tuple[int, dict[str, Any] | None]:
    """Read a complete frame and decode a successful snapshot document."""
    status, body = control_response(frame)
    return status, _snapshot(status, body)


def _snapshot(status: int, body: bytes) -> dict[str, Any] | None:
    return object_value(json.loads(body.decode())) if 200 <= status < 300 else None


class OperationsTcpRequest(QObject):
    """Own one FMS snapshot exchange and emit its decoded result."""

    finished = pyqtSignal(int, object)

    def __init__(
        self, port: int, parent: QObject | None = None, *, host: str = '127.0.0.1'
    ) -> None:
        """Use the source-compatible FMS loopback TCP and remote TLS policy."""
        super().__init__(parent)
        self._exchange = ControlTcpExchange(
            port, self, host=host, tls=host != '127.0.0.1'
        )
        self._exchange.finished.connect(self._complete)

    def start(self, token: str) -> None:
        """Send one authorized snapshot request."""
        try:
            self._exchange.start(snapshot_request(token))
        except ValueError:
            self.finished.emit(0, None)

    def cancel(self) -> None:
        """Cancel the exchange without delivering a result."""
        self._exchange.cancel()

    def _complete(self, status: int, body: bytes) -> None:
        try:
            snapshot = _snapshot(status, body)
        except (TypeError, ValueError, RecursionError):
            self.finished.emit(0, None)
        else:
            self.finished.emit(status, snapshot)
