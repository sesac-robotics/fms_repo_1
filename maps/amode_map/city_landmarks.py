"""Measured F-17 fixtures. No labels, callouts or guide text are baked in."""

from __future__ import annotations

from amode_map.city_art import Artwork
from amode_map.f17_features import (
    AREAS,
    BUILDINGS,
    BX0,
    PLACES,
    SIGNS,
    TREE_RADIUS,
    TREES,
    WALL,
)

GREEN = '#1f9e4a'
BLUE = '#1f6fd1'
BAY_INK = '#b2deff'

# A small set of strokes for the bay and speed markings. Both native vector
# resources and the two SVG renderers can show them without installing fonts.
_DIGITS = {
    '0': 'm0,-14 c-14,0 -14,28 0,28 c14,0 14,-28 0,-28 Z',
    '1': 'm-8,-7 l8,-7 v28 m-9,0 h18',
    '2': 'm-10,-7 c1,-14 30,-6 15,8 l-15,13 h21',
    '3': 'm-10,-10 c13,-12 26,5 11,10 c17,3 4,22 -12,10',
    '4': 'm5,15 v-29 l-16,19 h23',
    '5': 'm10,-14 h-17 v13 c20,-10 23,24 -3,12',
}


def _depot(art: Artwork) -> None:
    (x, _), _, (_, y), _ = AREAS['DEPOT']
    bays = [key for key, kind, *_ in PLACES if kind == 'parking_bay']
    first = AREAS[bays[0]][0][0]
    last = AREAS[bays[-1]][2][0]
    art.line([(x, y), (first, y)], GREEN, 20)
    art.dashes([(first, y), (last, y)], GREEN, 12, 21, 23)
    art.line([(last, y), (BX0, y)], GREEN, 20)
    for key in bays:
        (left, top), _, (right, bottom), _ = AREAS[key]
        art.line(
            [(left, top), (left, bottom), (right, bottom), (right, top)], GREEN, 12
        )
        cx, cy = (left + right) / 2, (top + bottom) / 2
        art.path(f'M{cx - 22},{cy + 15} v-30 h11 c15,0 15,16 0,16 h-11', BAY_INK, 5)
        art.path(f'M{cx + 14},{cy} ' + _DIGITS[key.removeprefix('P')], BAY_INK, 5)


def _loading_dock(art: Artwork) -> None:
    (x, y), _, (right, bottom), _ = AREAS['CARGO_LOAD']
    elbow = x + 152
    art.line([(right, y), (elbow, y), (elbow, y + 38), (x, y + 38)], BLUE, 12)
    art.line([(x, y + 38), (x, bottom - 38)], BLUE, 25)
    art.line(
        [(x, bottom - 38), (elbow, bottom - 38), (elbow, bottom), (right, bottom)],
        BLUE,
        12,
    )


def _signs(art: Artwork) -> None:
    for _, kind, (x, y) in SIGNS:
        art.disk(x, y, 32, '#e54437')
        art.disk(x, y, 26, '#ffffff')
        for digit, offset in zip(kind.removeprefix('speed_'), (-12, 12), strict=True):
            art.path(f'M{x + offset},{y} ' + _DIGITS[digit], '#171717', 4)


def landmarks() -> Artwork:
    """Return F-17 buildings, trees, signs, depot parking and cargo loading dock."""
    art = Artwork()
    for _, _, corners in BUILDINGS:
        (x, y), _, (right, bottom), _ = corners
        art.box(x, y, right - x, bottom - y, '#5b4a3a')
        art.line([*corners, corners[0]], '#c9a57a', 4)
    art.line(WALL, '#9a9a9a', 23)
    _depot(art)
    _loading_dock(art)
    _signs(art)
    for x, y in TREES:
        art.disk(x, y, TREE_RADIUS + 2, '#84cc97')
        art.disk(x, y, TREE_RADIUS - 2, '#2f6b3a')
    return art
