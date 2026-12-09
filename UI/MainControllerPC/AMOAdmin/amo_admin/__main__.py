"""Start the FMS desktop app: sign in, then the main window.

uv run amo-admin            # AMO_FMS_HOST / AMO_FMS_PORT set the defaults
"""

from __future__ import annotations

import os
import sys

from PyQt6.QtWidgets import QApplication, QDialog

from amo_admin.api import FmsApi
from amo_admin.net.client import Server
from amo_admin.ui.login import LoginDialog
from amo_admin.ui.style import SHEET
from amo_admin.ui.window import MainWindow

# v0.2 schematic places (same as the Main Control simulation). The depot
# position is a placeholder until the map team fixes it (maps/README.md).
PLACES = {
    'S1': (0.516, 0.913),
    'S2': (1.843, 0.913),
    'S3': (0.653, 0.427),
    'S4': (2.085, 0.255),
    'DEPOT': (0.2, 0.2),
}


def default_server() -> Server:
    return Server(
        os.environ.get('AMO_FMS_HOST', '127.0.0.1'),
        int(os.environ.get('AMO_FMS_PORT', '18087')),
    )


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName('AMoDE 관제')
    app.setStyleSheet(SHEET)
    # The sign-in dialog closes while the window is hidden; quit only on purpose
    # (main window closed, or sign-in cancelled).
    app.setQuitOnLastWindowClosed(False)
    api = FmsApi()
    window = MainWindow(api, PLACES)

    def sign_in() -> bool:
        dialog = LoginDialog(api, api.server if api.token else default_server())
        return dialog.exec() == QDialog.DialogCode.Accepted

    def signed_out(why: str) -> None:
        window.hide()
        if why == 'EXPIRED':
            window.notice.setText('세션이 끝났습니다. 다시 로그인하세요.')
        if sign_in():
            window.show()
        else:
            app.quit()

    api.signed_out.connect(signed_out)
    if not sign_in():
        return 0
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
