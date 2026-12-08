"""Fleet map: stops, depot and vehicles in map metres (x right, y up).

A vehicle whose last report is older than STALE_S is drawn faded with its age,
so an old position is never mistaken for a current one. Clicking a vehicle
selects it.
"""

from __future__ import annotations

import math
from datetime import datetime

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QGraphicsScene, QGraphicsView

from amo_admin.model import Snapshot, Vehicle
from amo_admin.ui import labels
from amo_admin.ui.style import STALE_S, vehicle_color

PX_PER_M = 320.0
VEHICLE_R = 13.0
_ID = 0  # QGraphicsItem data key holding the vehicle id.


class FleetMap(QGraphicsView):
    vehicle_clicked = pyqtSignal(int)

    def __init__(self, places: dict[str, tuple[float, float]], parent=None) -> None:
        super().__init__(parent)
        self.places = places
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumSize(420, 300)
        self.setBackgroundBrush(QColor('#f6f8fa'))
        self._fit = QRectF()

    def to_scene(self, x_m: float, y_m: float) -> QPointF:
        return QPointF(x_m * PX_PER_M, -y_m * PX_PER_M)

    def show_snapshot(
        self, snapshot: Snapshot, selected: int | None, now: datetime
    ) -> None:
        scene = self.scene()
        scene.clear()
        for key, (x, y) in self.places.items():
            self._place(key, self.to_scene(x, y))
        stacked: dict[tuple[int, int], int] = {}  # Vehicles at the same spot.
        for vehicle in snapshot.vehicles:
            if vehicle.x_m is None or vehicle.y_m is None:
                continue
            at = self.to_scene(vehicle.x_m, vehicle.y_m)
            spot = (round(at.x() / VEHICLE_R), round(at.y() / VEHICLE_R))
            nth = stacked[spot] = stacked.get(spot, -1) + 1
            self._vehicle(vehicle, vehicle.id == selected, vehicle.age_s(now), nth)
        bounds = scene.itemsBoundingRect().adjusted(-40, -40, 40, 40)
        if bounds != self._fit:  # Refit only when the drawing grows.
            self._fit = bounds
            self.fitInView(bounds, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        if not self._fit.isNull():
            self.fitInView(self._fit, Qt.AspectRatioMode.KeepAspectRatio)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        item = self.itemAt(event.position().toPoint())
        while item is not None and item.data(_ID) is None:
            item = item.parentItem()
        if item is not None:
            self.vehicle_clicked.emit(int(item.data(_ID)))
        super().mousePressEvent(event)

    def _place(self, key: str, at: QPointF) -> None:
        scene, depot = self.scene(), key == 'DEPOT'
        size = 26.0 if depot else 18.0
        rect = QRectF(at.x() - size / 2, at.y() - size / 2, size, size)
        pen = QPen(QColor('#57606a'), 1.5, Qt.PenStyle.DashLine if depot else
                   Qt.PenStyle.SolidLine)  # fmt: skip
        scene.addRect(rect, pen, QBrush(QColor('#ffffff')))
        text = scene.addText('차고' if depot else key, QFont('', 9))
        text.setDefaultTextColor(QColor('#57606a'))
        text.setPos(at.x() - text.boundingRect().width() / 2, at.y() + size / 2)

    def _vehicle(self, v: Vehicle, selected: bool, age: float | None, nth: int) -> None:
        """`nth` > 0: another vehicle is drawn at this spot; shift so both show."""
        scene, at = self.scene(), self.to_scene(v.x_m, v.y_m)
        at += QPointF(0.8 * VEHICLE_R * nth, 2.6 * VEHICLE_R * nth)
        color = vehicle_color(v)
        r = VEHICLE_R
        width = 3.0 if selected else 1.0
        body = scene.addEllipse(
            QRectF(at.x() - r, at.y() - r, 2 * r, 2 * r),
            QPen(QColor('#1f2328') if selected else color.darker(130), width),
            QBrush(color),
        )
        body.setData(_ID, v.id)
        if v.yaw_rad is not None:  # Heading: map yaw is counter-clockwise.
            tip = QPointF(at.x() + 1.8 * r * math.cos(v.yaw_rad),
                          at.y() - 1.8 * r * math.sin(v.yaw_rad))  # fmt: skip
            scene.addLine(at.x(), at.y(), tip.x(), tip.y(), QPen(color, 3))
        number = scene.addText(v.number.removeprefix('PINKY-'), QFont('', 9, 700))
        number.setDefaultTextColor(QColor('#ffffff'))
        number.setPos(at - number.boundingRect().center())
        number.setParentItem(body)
        caption = labels.state(v.status)
        if v.stopped:
            caption += f' · {labels.STOP_REASONS.get(v.stop_reason, v.stop_reason)}'
        stale = age is None or age > STALE_S
        if stale:
            caption += f' · {labels.age(age)}'
            body.setOpacity(0.45)
        text = scene.addText(f'{v.number}\n{caption}', QFont('', 9))
        text.setDefaultTextColor(QColor('#1f2328'))
        text.setPos(at.x() + r + 4, at.y() - r - 4)
        text.setData(_ID, v.id)
