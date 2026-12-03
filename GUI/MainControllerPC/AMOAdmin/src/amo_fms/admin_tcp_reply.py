"""Adapt one native staff TCP exchange to the existing Qt reply contract."""

from __future__ import annotations

from PyQt6.QtCore import QIODeviceBase, QObject, QTimer
from PyQt6.QtNetwork import QNetworkReply, QNetworkRequest

from .control_tcp import ControlTcpExchange


class AdminTcpReply(QNetworkReply):
    """Own one bounded TCP reply, preserving cancellation and HTTP-style API statuses."""

    def __init__(
        self, host: str, port: int, tls: bool, frame: bytes, parent: QObject
    ) -> None:
        """Queue an exchange so consumers can attach handlers before completion."""
        super().__init__(parent)
        self._body = b''
        self._frame = frame
        self._exchange = ControlTcpExchange(port, self, host=host, tls=tls)
        self._exchange.finished.connect(self._complete)
        self._start = QTimer(self)
        self._start.setSingleShot(True)
        self._start.timeout.connect(self._send)
        self.open(
            QIODeviceBase.OpenModeFlag.ReadOnly | QIODeviceBase.OpenModeFlag.Unbuffered
        )
        self._start.start(0)

    def _send(self) -> None:
        frame, self._frame = self._frame, b''
        if frame:
            self._exchange.start(frame)
        else:
            self._complete(0, b'')

    def abort(self) -> None:
        """Cancel before or during the exchange and finish the reply once."""
        if self.isFinished():
            return
        self._start.stop()
        self._frame = b''
        self._exchange.cancel()
        self._complete(0, b'', cancelled=True)

    def isSequential(self) -> bool:
        """Report a response stream without seeking."""
        return True

    def bytesAvailable(self) -> int:
        """Return buffered response bytes not yet read."""
        return len(self._body) + super().bytesAvailable()

    def readData(self, maxlen: int) -> bytes:
        """Read up to the requested number of buffered bytes."""
        data, self._body = self._body[:maxlen], self._body[maxlen:]
        return data

    def _complete(self, status: int, body: bytes, *, cancelled: bool = False) -> None:
        if self.isFinished():
            return
        self._body = body
        if status:
            self.setAttribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute, status)
        errors = QNetworkReply.NetworkError
        if cancelled:
            self.setError(errors.OperationCanceledError, 'Request cancelled')
        elif status == 0:
            self.setError(
                errors.RemoteHostClosedError, 'Main Control TCP exchange failed'
            )
        elif status >= 300:
            self.setError(errors.UnknownContentError, f'Main Control returned {status}')
        self.setFinished(True)
        if self._body:
            self.readyRead.emit()
        self.finished.emit()
