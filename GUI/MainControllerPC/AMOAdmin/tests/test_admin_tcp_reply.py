"""Exercise staff TCP requests through the existing Qt staff API contract."""

from __future__ import annotations

import json
import unittest
from base64 import b64decode, b64encode

from PyQt6.QtCore import QCoreApplication, QEventLoop, QTimer
from PyQt6.QtNetwork import QHostAddress, QNetworkReply, QNetworkRequest, QTcpServer

from amo_fms.staff_api import StaffApi


class AdminTcpReplyTests(unittest.TestCase):
    """Run the Qt adapter against an isolated loopback peer."""

    def test_replies_carry_status_and_body_for_json_put(self) -> None:
        app = QCoreApplication.instance() or QCoreApplication([])
        self.assertIsNotNone(app)
        server = QTcpServer()
        self.assertTrue(server.listen(QHostAddress('127.0.0.1'), 0))
        buffer = bytearray()
        messages = []
        response = json.dumps(
            {
                'status': 200,
                'headers': {},
                'body': b64encode(b'{"saved":true}').decode(),
            }
        ).encode()

        def accept() -> None:
            peer = server.nextPendingConnection()

            def read() -> None:
                buffer.extend(bytes(peer.readAll()))
                if (
                    len(buffer) >= 4
                    and int.from_bytes(buffer[:4], 'big') == len(buffer) - 4
                ):
                    messages.append(json.loads(buffer[4:]))
                    peer.write(len(response).to_bytes(4, 'big') + response)

            peer.readyRead.connect(read)
            read()

        server.newConnection.connect(accept)
        api = StaffApi('', tcp=('127.0.0.1', server.serverPort(), False))
        reply = api.web_request('/api/admin/menu/overview', {'visible': True}, put=True)
        loop = QEventLoop()
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)
        reply.finished.connect(loop.quit)
        timeout.start(2_000)
        try:
            loop.exec()
            self.assertEqual(reply.error(), QNetworkReply.NetworkError.NoError)
            self.assertEqual(
                reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute), 200
            )
            self.assertEqual(json.loads(bytes(reply.readAll())), {'saved': True})
            self.assertEqual(messages[0]['method'], 'PUT')
            self.assertEqual(messages[0]['path'], '/api/admin/menu/overview')
            self.assertEqual(
                json.loads(b64decode(messages[0]['body'])), {'visible': True}
            )
        finally:
            timeout.stop()
            reply.abort()
            reply.deleteLater()
            server.close()

    def test_cancel_finishes_once_without_connecting(self) -> None:
        app = QCoreApplication.instance() or QCoreApplication([])
        self.assertIsNotNone(app)
        api = StaffApi('', tcp=('127.0.0.1', 1, False))
        reply = api.web_request('/api/operations')
        calls = []
        reply.finished.connect(lambda: calls.append(reply.error()))
        reply.abort()
        reply.abort()
        app.processEvents()
        self.assertEqual(calls, [QNetworkReply.NetworkError.OperationCanceledError])
        reply.deleteLater()
