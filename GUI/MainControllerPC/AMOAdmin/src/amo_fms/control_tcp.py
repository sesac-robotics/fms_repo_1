"""Length-prefixed Main Control transport and asynchronous Qt socket ownership."""

from __future__ import annotations

import json
from base64 import b64decode, b64encode
from typing import Any

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtNetwork import QSslSocket, QTcpSocket

from .models import object_value

MAX_FRAME_BYTES = 1024 * 1024
PREFIX_BYTES = 4
TIMEOUT_MS = 10_000


def control_request(
    method: str, path: str, token: str, body: dict[str, Any] | None = None
) -> bytes:
    """Encode the method, relative API path, bearer and optional JSON as a UTF-8 frame."""
    if any(char.isspace() for char in token):
        raise ValueError('Invalid bearer token.')
    headers = {'Accept': ['application/json']}
    if token:
        headers['Authorization'] = [f'Bearer {token}']
    if body is not None:
        headers['Content-Type'] = ['application/json']
    message = {
        'method': method,
        'path': path,
        'headers': headers,
        'body': b64encode(json.dumps(body, allow_nan=False).encode()).decode()
        if body is not None
        else '',
    }
    payload = json.dumps(message, separators=(',', ':')).encode()
    if len(payload) > MAX_FRAME_BYTES:
        raise ValueError('Request too large.')
    return len(payload).to_bytes(PREFIX_BYTES, 'big') + payload


def control_response(frame: bytes) -> tuple[int, bytes]:
    """Validate a complete response frame and decode its bounded response body."""
    size = int.from_bytes(frame[:PREFIX_BYTES], 'big')
    if not 0 < size <= MAX_FRAME_BYTES or len(frame) != PREFIX_BYTES + size:
        raise ValueError('Invalid frame size.')
    envelope = object_value(json.loads(frame[PREFIX_BYTES:].decode()))
    status = envelope.get('status')
    data = envelope.get('body')
    headers = envelope.get('headers')
    if (
        type(status) is not int
        or not 200 <= status <= 599
        or not isinstance(data, str)
        or not isinstance(headers, dict)
    ):
        raise ValueError('Invalid response envelope.')
    return status, b64decode(data, validate=True)


class ControlTcpExchange(QObject):
    """Own a single asynchronous control socket and its millisecond deadline."""

    finished = pyqtSignal(int, object)

    def __init__(
        self, port: int, parent: QObject | None = None, *, host: str, tls: bool
    ) -> None:
        """Use a verified TLS socket or a caller-selected loopback TCP socket."""
        super().__init__(parent)
        self._port = port
        self._host = host
        self._socket: QTcpSocket
        # Slots may abort the socket. Let native socket notifications finish first.
        queued = Qt.ConnectionType.QueuedConnection
        if not tls:
            self._socket = QTcpSocket(self)
            self._socket.connected.connect(self._send, queued)
        else:
            secure = QSslSocket(self)
            secure.encrypted.connect(self._send, queued)
            self._socket = secure
        self._socket.setReadBufferSize(PREFIX_BYTES + MAX_FRAME_BYTES)
        self._socket.readyRead.connect(self._read, queued)
        self._socket.disconnected.connect(self._disconnected, queued)
        self._socket.errorOccurred.connect(self._disconnected, queued)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._finish)
        self._outgoing = b''
        self._response = bytearray()
        self._closed = False

    def start(self, frame: bytes) -> None:
        """Send one pre-encoded frame, completing once or timing out."""
        self._outgoing = frame
        self._timer.start(TIMEOUT_MS)
        if isinstance(self._socket, QSslSocket):
            self._socket.connectToHostEncrypted(self._host, self._port)
        else:
            self._socket.connectToHost(self._host, self._port)

    def cancel(self) -> None:
        """Release the socket and timer without signaling a cancelled result."""
        self._close()

    def _send(self) -> None:
        if self._closed:
            return
        outgoing, self._outgoing = self._outgoing, b''
        if self._socket.write(outgoing) != len(outgoing):
            self._finish()

    def _read(self) -> None:
        if self._closed:
            return
        available = self._socket.bytesAvailable()
        if available > PREFIX_BYTES + MAX_FRAME_BYTES - len(self._response):
            self._finish()
            return
        self._response.extend(bytes(self._socket.read(available)))
        if len(self._response) < PREFIX_BYTES:
            return
        size = int.from_bytes(self._response[:PREFIX_BYTES], 'big')
        if not 0 < size <= MAX_FRAME_BYTES:
            self._finish()
            return
        if len(self._response) < PREFIX_BYTES + size:
            return
        try:
            status, payload = control_response(bytes(self._response))
        except (TypeError, ValueError, RecursionError):
            self._finish()
            return
        self._finish(status, payload)

    def _disconnected(self) -> None:
        self._read()
        self._finish()

    def _close(self) -> None:
        self._closed = True
        self._timer.stop()
        self._socket.abort()
        self._outgoing = b''
        self._response.clear()

    def _finish(self, status: int = 0, payload: bytes = b'') -> None:
        if self._closed:
            return
        self._close()
        self.finished.emit(status, payload)
