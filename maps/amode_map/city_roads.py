"""F-17 keep variant. Coordinates are board millimetres from the upper left."""

from __future__ import annotations

from amode_map import f17_features as feat
from amode_map.city_art import Artwork
from amode_map.f17 import build
from amode_map.shapes import H, L, R, W, arc

PAINT = '#f4f4f4'
FLOOR = '#0c0c0c'
YELLOW = '#ffcc00'
HATCH = '#ffbf50'


def _bend(x: float, y: float, radius: float = R, *, clockwise: bool = False) -> str:
    """A circular corner ending at the next tangent in the drawing frame."""
    return f'A{radius:g},{radius:g} 0 0 {int(clockwise)} {x:g},{y:g}'


def _loop(art: Artwork) -> None:
    west, east = feat.TOP_X[0], feat.TOP_X[-1]
    north, south = feat.SIDE_Y[0], feat.SIDE_Y[-1]
    left, right, bottom = feat.OUT - L / 2, feat.ROUT + L / 2, feat.BOT + L / 2
    # The outside edge wraps two lanes at the top but only one at the bottom.
    upper, lower = R + 2 * L, R + L
    art.path(
        f'M{west:g},{left:g} H{east:g} '
        f'{_bend(right, north, upper, clockwise=True)} V{south:g} '
        f'{_bend(east + L, bottom, lower, clockwise=True)} H{west - L:g} '
        f'{_bend(left, south, lower, clockwise=True)} V{north:g} '
        f'{_bend(west, left, upper, clockwise=True)} Z',
        PAINT,
        20,
    )
    inset = (feat.OUT + feat.INN) / 2
    art.dashes([(west, inset), (east, inset)], PAINT, 15, 45, 40)
    for x in (inset, (feat.ROUT + feat.RINN) / 2):
        art.dashes([(x, north), (x, south)], PAINT, 15, 45, 40)
    for x, start, end in ((west, 180, 270), (east, 270, 360)):
        art.dashes(arc((x, north), R + L, start, end).points, PAINT, 15, 45, 40)
    for x, end in ((west, 180), (east, 0)):
        art.dashes(arc((x, south), R + L, 90, end).points, PAINT)


def _islands(art: Artwork) -> None:
    west, depot_turn, dock_turn, east = feat.TOP_X
    north, upper, _, lower, south = feat.SIDE_Y
    (left, top), _, (_, gate), _ = feat.AREAS['DEPOT']
    (_, entrance), _, (right, exit_y), _ = feat.AREAS['CARGO_LOAD']
    # Leave the edges facing the depot gate and the loading dock open.
    art.path(
        f'M{left:g},{gate:g} V{upper:g} {_bend(west, feat.NY)} H{depot_turn:g} '
        f'{_bend(feat.BX0, upper)} V{north:g} {_bend(depot_turn, top)}',
        PAINT,
        20,
    )
    art.path(
        f'M{right:g},{entrance:g} V{north:g} {_bend(east, top)} H{dock_turn:g} '
        f'{_bend(feat.EX, north)} V{upper:g} {_bend(dock_turn, feat.NY)} '
        f'H{east:g} {_bend(right, upper)} V{exit_y:g}',
        PAINT,
        20,
    )
    art.dashes([(left, gate), (left, north)], PAINT)
    art.dashes(arc((west, north), R, 180, 270).points, PAINT)
    art.dashes([(west, top), (depot_turn, top)], PAINT)
    art.dashes([(depot_turn, top), (dock_turn, top)], PAINT, 15, 26, 29)
    bottom = feat.BOT - L / 2
    art.path(
        f'M{west:g},{feat.SY:g} H{east:g} M{west:g},{bottom:g} H{east:g}', PAINT, 20
    )
    for x, center, angle in ((left, west, 180), (right, east, 0)):
        art.dashes([(x, upper), (x, lower)], PAINT, 15, 26, 29)
        art.dashes([(x, lower), (x, south)], PAINT)
        art.dashes(arc((center, lower), R, angle, 270 if angle else -90).points, PAINT)
        art.dashes(arc((center, south), R, angle, 90).points, PAINT)


def _intersection(art: Artwork) -> None:
    # Two radii bound each of the left-turn paths in the 390 mm T-junction.
    for x, end in ((feat.BX0, 0), (feat.EX, 180)):
        for radius in (L, 2 * L):
            art.dashes(arc((x, feat.NY), radius, 90, end).points, PAINT, 12, 21, 23)
    x, y = (feat.SB_X + feat.NB_X) / 2, (feat.WB_Y + feat.EB_Y) / 2
    # Dividers meet the near edge of each crossing, leaving the zebra clear.
    walks = dict(feat.CROSSWALKS)
    north = walks['CW-N'][0][1]
    west = walks['CW-W'][0][0]
    east = walks['CW-E'][2][0]
    art.line([(x, feat.SIDE_Y[0]), (x, north)], YELLOW, 15)
    art.line([(feat.TOP_X[0], y), (west, y)], YELLOW, 15)
    art.line([(east, y), (feat.TOP_X[-1], y)], YELLOW, 15)


def _arrows(art: Artwork) -> None:
    for x, y, dx, dy in [
        (1758, feat.OUT, 1, 0),
        (1758, feat.INN, 1, 0),
        (feat.OUT, 742, 0, -1),
        (feat.INN, 742, 0, -1),
        (feat.RINN, 1306, 0, 1),
        (feat.ROUT, 1306, 0, 1),
        (1450, feat.BOT, -1, 0),
    ]:
        art.line([(x - 53 * dx, y - 53 * dy), (x + 28 * dx, y + 28 * dy)], PAINT, 12)
        art.path(
            f'M{x + 60 * dx},{y + 60 * dy} l{-39 * dx + 20 * dy},{-39 * dy - 20 * dx} '
            f'l{-40 * dy},{40 * dx} Z',
            PAINT,
        )
    # Permitted directions at north, west and east approaches respectively.
    art.path(
        'M1220,890 l32,-20 v14 h25 v-34 h12 v34 h24 v-14 l32,20 -32,20 v-14 h-61 v14 Z '
        'M930,1391 h35 v-25 h-14 l20,-32 20,32 h-14 v25 h18 v-14 l32,20 -32,20 v-14 h-65 Z '
        'M1832,1196 h-35 v-25 h14 l-20,-32 -20,32 h14 v25 h-18 v-14 l-32,20 32,20 v-14 h65 Z',
        PAINT,
    )


def crossings() -> Artwork:
    """Return the zebra crossings, stop bars and school-zone road paint."""
    art = Artwork()
    _, _, school = next(z for z in feat.ZONES if z[1] == 'school_30')
    (x, y), _, (right, bottom), _ = school
    art.box(x, y, right - x, bottom - y, '#a8322a')
    # The speed limit is a rotated road stencil, independent of device fonts.
    art.path(
        'M1580,2144 C1556,2122 1583,2090 1607,2122 '
        'C1627,2087 1657,2123 1632,2145 '
        'M1608,2075 C1559,2075 1559,2031 1608,2031 S1657,2075 1608,2075 Z',
        '#ffffff',
        16,
    )
    for _, outline in feat.CROSSWALKS:
        (x, y), _, (right, bottom), _ = outline
        w, h = right - x, bottom - y
        for i in range(round(max(w, h) / 50)):
            if w > h:
                art.box(x + 11 + 50 * i, y, 25, h, PAINT)
            else:
                art.box(x, y + 11 + 50 * i, w, 25, PAINT)
    for _, line, *_ in feat.STOP_LINES:
        art.line(line, PAINT, 25)
    return art


def unloading() -> Artwork:
    """Return only active unloading guides, alignment box, platform and exit."""
    art = Artwork()
    lanes = build().lanelets
    for key in ('yard_in', 'yard_out'):
        art.dashes(lanes[key].piece.points, HATCH, 10, 28, 27)
    right, end, start, left = feat.BOX_X
    top, bottom = feat.YY - L / 2, feat.YY + L / 2
    for offset in range(33, int(end - start + L), 33):
        x = start - L + offset
        a, b = max(start, x), min(x + L, end)
        art.line([(a, bottom - (a - x)), (b, bottom - (b - x))], HATCH, 4)
    art.line(
        [(left, top), (right, top), (right, bottom), (left, bottom), (left, top)],
        PAINT,
        12,
    )
    for x in (start, end):
        art.line([(x, top), (x, bottom)], PAINT, 12)
    return art


def streets(cargo: bool = False) -> Artwork:
    """Draw the standard floor. The optional yard changes paint only."""
    art = Artwork()
    art.box(0, 0, W, H, FLOOR)
    _loop(art)
    _islands(art)
    _intersection(art)
    _arrows(art)
    if cargo:
        art.paths.extend(unloading().paths)
    return art
