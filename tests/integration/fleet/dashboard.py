"""Run the actual PyQt staff client offscreen against the disposable IF-03 port."""

import sys
from pathlib import Path

from amo_admin.api import FmsApi
from amo_admin.net.client import Server
from amo_admin.road_map import load
from amo_admin.ui.style import SHEET
from amo_admin.ui.tables import REQUEST_ID
from amo_admin.ui.window import MainWindow
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication


def capture(port: int, request: int) -> None:
    """Sign in locally and save a screenshot only after verifying the displayed trip."""
    app = QApplication([])
    app.setStyle('Fusion')
    app.setStyleSheet(SHEET)
    api = FmsApi()
    window = MainWindow(api, load())
    window.resize(1580, 900)
    window.show()
    api.snapshot.connect(lambda _: QTimer.singleShot(100, app.quit))
    QTimer.singleShot(8000, app.quit)
    api.sign_in(
        Server('127.0.0.1', port), 'staff@example.test', 'integration test only'
    )
    app.exec()
    view = window.snapshot
    assert api.token and len(view.vehicles) == 4 and len(view.signals) == 1
    assert view.requests[0].status == 'COMPLETED' and view.requests[0].id == request
    assert window.history.requests.item(0, 0).data(REQUEST_ID) == request
    assert window.history.requests.item(0, 3).text()
    target = Path('build/fleet-result.png')
    if not window.grab().save(str(target)):
        raise OSError('Could not write the FMS screenshot')


if __name__ == '__main__':
    capture(int(sys.argv[1]), int(sys.argv[2]))
