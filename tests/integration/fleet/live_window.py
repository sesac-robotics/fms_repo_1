"""Present the real IF-03 dashboard beside the emulator on the primary monitor."""

import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path

from amo_admin.api import FmsApi
from amo_admin.model import Snapshot
from amo_admin.net.client import Server
from amo_admin.road_map import load
from amo_admin.ui import labels, services
from amo_admin.ui.style import SHEET
from amo_admin.ui.window import MainWindow
from live_panel import RideBanner
from PyQt6.QtCore import QPointF, QRect, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QFont, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication

POLL_MS = 125


def arrange(window: MainWindow, screen: QRect, avd: str) -> None:
    """Keep the dashboard and the matching emulator side by side where space permits."""
    width = screen.width()
    if shutil.which('wmctrl'):
        rows = subprocess.check_output(['wmctrl', '-lG'], text=True).splitlines()
        for row in rows:
            if f'Android Emulator - {avd}:' not in row:
                continue
            ident, _, _, _, w, h, *_ = row.split()
            width = max(1000, screen.width() - int(w) - 152)
            x = screen.right() - int(w) - 76
            y = screen.top() + max(58, (screen.height() - int(h)) // 2)
            subprocess.run(
                ['wmctrl', '-ir', ident, '-e', f'0,{x},{y},-1,-1'], check=False
            )
            subprocess.run(['wmctrl', '-ia', ident], check=False)
            break
    window.resize(width - 18, min(950, screen.height() - 115))
    window.move(screen.left() + 10, screen.top() + 60)


class Presentation:
    """Draw the last three seconds of observed positions for the Android booking."""

    def __init__(self, window: MainWindow) -> None:
        self.window = window
        self.banner = RideBanner(window)
        self.stops = []
        scene = window.map.scene()
        for color in ('#007869', '#b64f09'):
            ink = QColor(color)
            ring = scene.addEllipse(-16, -16, 32, 32, QPen(ink, 3))
            ring.setZValue(8)
            badge = scene.addRect(-32, -48, 64, 25, QPen(ink), QBrush(ink))
            badge.setParentItem(ring)
            label = scene.addSimpleText('', QFont('', 11, 600))
            label.setParentItem(badge)
            label.setBrush(QBrush(QColor('white')))
            ring.hide()
            self.stops.append((ring, label))
        self.points: deque[QPointF] = deque(maxlen=3000 // POLL_MS)
        pen = QPen(QColor('#2695ed'), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        self.trail = window.map.scene().addPath(QPainterPath(), pen)
        self.trail.setZValue(9)
        self.last = None
        self.tracked = None
        self.captured: set[str] = set()

    def update(self, snapshot: Snapshot) -> None:
        """Read the single demo passenger's current request and the active mock car."""
        if not snapshot.requests:
            return
        ride = snapshot.requests[0]
        car = next((v for v in snapshot.vehicles if v.number == ride.vehicle_no), None)
        self.banner.display(ride, car)
        closed = ride.status in {'COMPLETED', 'CANCELLED', 'FAILED'} or (
            ride.service_type == 'CARGO'
            and ride.service_phase in {'TO_DECOUPLE', 'DECOUPLE_WAIT'}
        )
        current = (ride.id, ride.destination, car.id if car else None, closed)
        if current != self.tracked:
            places = self.window.map.road.place_points()
            marked = {key for key in (ride.pickup, ride.destination) if key in places}
            self.window.map.set_badged_stops(set() if closed else marked)
            for (stop, label), key, action in zip(
                self.stops,
                (ride.pickup, ride.destination),
                services.stops(ride),
                strict=True,
            ):
                stop.setVisible(not closed and key in places)
                if key in places:
                    stop.setPos(self.window.map.to_scene(*places[key]))
                    label.setText(f'{labels.place(key)} {action}')
                    width = label.boundingRect().width() + 16
                    # The S2 road runs north. Leave space above it for the car label.
                    x, y = (-width / 2 - 22, 0) if key == 'S2' else (0, -35.5)
                    label.parentItem().setRect(x - width / 2, y - 12.5, width, 25)
                    label.setPos(QPointF(x, y) - label.boundingRect().center())
            self.points.clear()
            self.tracked = current
        status = services.phase(ride)
        text = f'Android  #{ride.id}  {services.name(ride)}  {labels.route(ride)}  {status}'
        if car:
            text += f'  {car.number}'
        if self.last != text:
            print(text)
            self.last = text
        if car and car.x_m is not None and car.y_m is not None:
            self.points.append(self.window.map.to_scene(car.x_m, car.y_m))
        else:
            self.points.clear()
        path = QPainterPath()
        if self.points:
            path.moveTo(self.points[0])
            for point in self.points:
                path.lineTo(point)
        self.trail.setPath(path)
        file = {
            'ONE_WAY': 'live-fms',
            'RENT': 'live-rental',
            'CARGO': 'live-cargo',
        }.get(ride.service_type)
        if (
            file
            and file not in self.captured
            and car
            and path.length() > 45
            and ride.status == 'IN_PROGRESS'
        ):
            self.captured.add(file)
            print(f'FMS received changing map positions for {car.number}.')
            self.window.grab().save(str(Path('build') / f'{file}.png'))


def place_browser(pid: int) -> None:
    """Put only the demo Chrome window on a second landscape display, when present."""
    if not pid or not shutil.which('wmctrl'):
        return
    screens = [
        screen.availableGeometry()
        for screen in QApplication.screens()
        if screen != QApplication.primaryScreen()
    ]
    other = next((s for s in screens if s.width() > s.height()), None)
    if other is None:
        return
    for row in subprocess.check_output(['wmctrl', '-lp'], text=True).splitlines():
        ident, _, owner, *_ = row.split()
        if owner == str(pid) and 'AMoDE · Admin Web' in row:
            bounds = f'0,{other.x() + 12},{other.y() + 42},{other.width() - 36},{other.height() - 96}'
            subprocess.run(['wmctrl', '-ir', ident, '-e', bounds], check=False)
            break


def show(port: int, avd: str, browser_pid: int) -> int:
    """Sign into the isolated simulator and end the session when this window closes."""
    app = QApplication([])
    app.setStyle('Fusion')
    app.setStyleSheet(SHEET)
    api = FmsApi(poll_ms=POLL_MS)
    window = MainWindow(api, load())
    window.setWindowTitle('AMoDE Live  ·  FMS')
    view = Presentation(window)
    api.snapshot.connect(view.update)
    api.signed_out.connect(app.quit)
    api.sign_in_failed.connect(lambda _: app.exit(1))
    api.sign_in(
        Server('127.0.0.1', port), 'admin@amo.local', sys.stdin.readline().strip()
    )
    screen = app.primaryScreen().availableGeometry()
    place_browser(browser_pid)
    window.show()
    QTimer.singleShot(150, lambda: arrange(window, screen, avd))
    return app.exec()


if __name__ == '__main__':
    sys.exit(show(int(sys.argv[1]), sys.argv[2], int(sys.argv[3])))
