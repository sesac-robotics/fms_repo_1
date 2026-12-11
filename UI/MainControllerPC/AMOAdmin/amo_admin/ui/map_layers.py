"""Static layers of the fleet map, drawn once from the road map.

Each layer is one item group so the operator can hide it. Sizes are in scene
pixels (PX_PER_M per metre); the lane surface is the real 195 mm lane width.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QGraphicsItem, QGraphicsItemGroup, QGraphicsScene

from amo_admin.road_map import Point, RoadMap
from amo_admin.ui import city_map, labels

PX_PER_M = 320.0
LANE_W = 0.195 * PX_PER_M
LAYERS = {  # key: (label, z order)
    'road': ('도로', 0),
    'zones': ('횡단보도·보호구역', 1),
    'lanes': ('차로 중심선', 2),
    'signals': ('신호·정지선', 3),
    'places': ('장소', 4),
    'props': ('건물·소품', 0.5),
}
MANEUVER = {'left': '#8250df', 'right': '#bf8700', 'straight': '#1a7f37'}
PLACE_KIND = {
    'stop': '정류장',
    'depot': '차고',
    'cargo_load': '상차',
    'cargo_unload': '하차',
}


def to_scene(p: Point) -> QPointF:
    return QPointF(p[0] * PX_PER_M, -p[1] * PX_PER_M)


def _path(points, closed: bool = False) -> QPainterPath:
    path = QPainterPath(to_scene(points[0]))
    for p in points[1:]:
        path.lineTo(to_scene(p))
    if closed:
        path.closeSubpath()
    return path


def _pen(color: str, width: float, style=Qt.PenStyle.SolidLine) -> QPen:
    pen = QPen(QColor(color), width, style)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    return pen


def _text(
    scene: QGraphicsScene, group, text: str, at: QPointF, size=8, color='#57606a'
):
    item = city_map.MapCaption(scene, text, QFont('', size, 600))
    item.setDefaultTextColor(QColor(color))
    item.setPos(at - item.boundingRect().center())
    group.addToGroup(item)
    return item


def build(scene: QGraphicsScene, road: RoadMap) -> dict[str, QGraphicsItemGroup]:
    groups = {}
    for key, (_, z) in LAYERS.items():
        group = QGraphicsItemGroup()
        group.setZValue(z)
        scene.addItem(group)
        groups[key] = group
    illustrated = city_map.add_city(road, groups, PX_PER_M)
    if not illustrated:
        _road(scene, road, groups['road'])
        _zones(scene, road, groups['zones'])
        _props(scene, road, groups['props'])
    _lanes(scene, road, groups['lanes'])
    _signals(scene, road, groups['signals'], illustrated)
    _places(scene, road, groups['places'], illustrated)
    return groups


def _add(group: QGraphicsItemGroup, item: QGraphicsItem) -> None:
    group.addToGroup(item)


def _road(scene, road: RoadMap, group) -> None:
    w, h = road.board
    board = scene.addRect(0, -h * PX_PER_M, w * PX_PER_M, h * PX_PER_M,
                          _pen('#d0d7de', 1), QBrush(QColor('#ffffff')))  # fmt: skip
    _add(group, board)
    surface = QPen(QColor('#c9ced4'), LANE_W)
    surface.setCapStyle(Qt.PenCapStyle.RoundCap)
    surface.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    for lane in road.lanes:
        _add(group, scene.addPath(_path(lane.points), surface))


ZONE_STYLE = {
    # kind: (fill RGBA, outline, label, label colour)
    'school_30': ((207, 34, 46, 60), '#cf222e', '어린이 보호구역 30', '#a40e26'),
    'cargo_align': ((31, 111, 209, 50), '#1f6fd1', '하차 정렬', '#0b4a9a'),
    'cargo_exit': ((31, 111, 209, 50), '#1f6fd1', '하차 이탈', '#0b4a9a'),
}


def _zones(scene, road: RoadMap, group) -> None:
    for zone in road.zones:
        fill, line, label, ink = ZONE_STYLE.get(zone.kind, ZONE_STYLE['school_30'])
        brush = QBrush(QColor(*fill))
        item = scene.addPath(_path(zone.shape, True), _pen(line, 1), brush)
        _add(group, item)
        _text(scene, group, label, item.boundingRect().center(), 9, ink)
    for walk in road.crosswalks:
        brush = QBrush(QColor('#ffffff'), Qt.BrushStyle.BDiagPattern)
        _add(group, scene.addPath(_path(walk.shape, True), _pen('#8c959f', 1), brush))


def _lanes(scene, road: RoadMap, group) -> None:
    for lane in road.lanes:
        if lane.road == 'yard':
            continue
        color = MANEUVER.get(lane.maneuver, '#6e7781')
        style = (
            Qt.PenStyle.DashLine if lane.road == 'junction' else Qt.PenStyle.SolidLine
        )
        _add(group, scene.addPath(_path(lane.points), _pen(color, 1.2, style)))
        mid = len(lane.points) // 2
        a, b = to_scene(lane.points[mid - 1]), to_scene(lane.points[mid])
        angle = math.atan2(b.y() - a.y(), b.x() - a.x())
        head = QPolygonF([b + QPointF(6 * math.cos(angle + s), 6 * math.sin(angle + s))
                          for s in (math.pi * 0.85, 0.0, -math.pi * 0.85)])  # fmt: skip
        head[1] = b + QPointF(4 * math.cos(angle), 4 * math.sin(angle))
        _add(group, scene.addPolygon(head, _pen(color, 1), QBrush(QColor(color))))


def _signals(scene, road: RoadMap, group, illustrated: bool) -> None:
    if not illustrated:
        for line in road.stop_lines:
            _add(group, scene.addPath(_path(line.shape), _pen('#cf222e', 5)))
    for signal in road.signals:
        head, pole = to_scene(signal.point), to_scene(signal.shape[0])
        if pole != head:
            _add(group, scene.addLine(pole.x(), pole.y(), head.x(), head.y(),
                                      _pen('#57606a', 2)))  # fmt: skip
        dot = scene.addEllipse(head.x() - 7, head.y() - 7, 14, 14,
                               _pen('#1f2328', 1.5), QBrush(QColor('#afb8c1')))  # fmt: skip
        dot.setData(1, signal.id)  # Signal id, for the state colour.
        _add(group, dot)
        dot.setToolTip(signal.id)


def _places(scene, road: RoadMap, group, illustrated: bool) -> None:
    for place in road.places:
        if illustrated and place.kind in {'cargo_unload', 'parking_bay'}:
            continue
        if place.shape and not illustrated:
            dash = Qt.PenStyle.DashLine
            _add(
                group, scene.addPath(_path(place.shape, True), _pen('#0969da', 1, dash))
            )
        if place.point is None:
            continue
        at, size = to_scene(place.point), 16.0
        if place.kind == 'stop':
            _add(group, scene.addEllipse(at.x() - size / 2, at.y() - size / 2, size, size,
                                      _pen('#ffffff', 2), QBrush(QColor('#14506d'))))  # fmt: skip
        name = PLACE_KIND.get(place.kind, '')
        label = (
            labels.place(place.id) if place.kind in ('stop', 'parking_bay') else name
        )
        if place.kind == 'depot' and place.shape:
            top = _path(place.shape, True).boundingRect().top()
            at.setY((top + at.y()) / 2 if illustrated else top - 11)
        caption = _text(
            scene, group, label, at + QPointF(0, 0 if place.shape else 16), 9, '#143b54'
        )
        if place.kind == 'stop':
            caption.setData(2, place.id)


def _props(scene, road: RoadMap, group) -> None:
    for wall in road.walls:
        _add(group, scene.addPath(_path(wall), _pen('#698277', 3)))
    for prop in road.props:
        if prop.kind == 'tree':
            at, r = to_scene(prop.point), (prop.radius_m or 0.03) * PX_PER_M
            _add(group, scene.addEllipse(at.x() - r, at.y() - r, 2 * r, 2 * r,
                                         _pen('#1a7f37', 1), QBrush(QColor('#aceebb'))))  # fmt: skip
        elif prop.kind.startswith('speed_'):
            at = to_scene(prop.point)
            _add(group, scene.addEllipse(at.x() - 9, at.y() - 9, 18, 18,
                                         _pen('#cf222e', 2), QBrush(QColor('#ffffff'))))  # fmt: skip
            _text(scene, group, prop.kind.removeprefix('speed_'), at, 7, '#1f2328')
        elif prop.shape:
            item = scene.addPath(_path(prop.shape, True), _pen('#8a6d3b', 1),
                                 QBrush(QColor('#f2e5cf')))  # fmt: skip
            _add(group, item)
