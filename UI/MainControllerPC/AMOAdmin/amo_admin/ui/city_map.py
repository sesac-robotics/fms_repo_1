"""Render the shared F-17 floor markings beneath live operator overlays."""

from __future__ import annotations

from amode_map.city import layers
from amode_map.city_art import Artwork, svg
from amode_map.city_roads import unloading
from amode_map.f17 import MAP_ID, VERSION
from amode_map.shapes import H, W
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtSvgWidgets import QGraphicsSvgItem
from PyQt6.QtWidgets import (
    QGraphicsItemGroup,
    QGraphicsScene,
    QGraphicsTextItem,
    QStyleOptionGraphicsItem,
    QWidget,
)

from amo_admin.model import Snapshot
from amo_admin.road_map import RoadMap


def _matches(road: RoadMap) -> bool:
    return (road.map_id, road.version, road.board) == (
        MAP_ID,
        VERSION,
        (W / 1000, H / 1000),
    )


def _paint(art: Artwork, scale: float) -> QGraphicsSvgItem:
    item = QGraphicsSvgItem()
    renderer = QSvgRenderer(svg(art).encode(), item)
    if not renderer.isValid():
        raise ValueError('Invalid F-17 floor artwork')
    item.setSharedRenderer(renderer)
    item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
    item.setScale(scale / 1000)
    item.setPos(0, -H * scale / 1000)
    return item


def add_city(
    road: RoadMap, groups: dict[str, QGraphicsItemGroup], scale: float
) -> bool:
    """Draw the floor at scene pixels per metre. Leave other board versions alone."""
    if not _matches(road):
        return False
    for name, art in layers().items():
        groups[name].addToGroup(_paint(art, scale))
    groups['lanes'].hide()
    return True


def yard_guide(
    road: RoadMap, zones: QGraphicsItemGroup, scale: float
) -> QGraphicsItemGroup | None:
    """Build the optional yard paint once. The operator's zones toggle takes priority."""
    if not _matches(road):
        return None
    guide = QGraphicsItemGroup(zones)
    guide.addToGroup(_paint(unloading(), scale))
    guide.hide()
    return guide


def unloading_now(snapshot: Snapshot) -> bool:
    """Cargo delivery is at a customer stop. Only the subsequent cart return uses the yard."""
    fleet = {v.number for v in snapshot.vehicles}
    return any(
        r.service_type == 'CARGO'
        and r.status in {'ASSIGNED', 'IN_PROGRESS'}
        and r.vehicle_no in fleet
        and r.service_phase in {'TO_DECOUPLE', 'DECOUPLE_WAIT'}
        for r in snapshot.requests
    )


class MapCaption(QGraphicsTextItem):
    """Keep map labels legible over paint, roofs and stacked vehicle markers."""

    def __init__(self, scene: QGraphicsScene, text: str, font: QFont) -> None:
        super().__init__(text)
        self.setFont(font)
        self.document().setDocumentMargin(3)
        scene.addItem(self)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        """Paint the label's paper background without changing its text or hit area."""
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 252, 235))
        painter.drawRoundedRect(self.boundingRect(), 5, 5)
        painter.restore()
        super().paint(painter, option, widget)
