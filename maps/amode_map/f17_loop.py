"""F-17 outer loop: one-way clockwise, two lanes on the left, top and right
sides and one lane along the bottom (with the cargo unloading lane).

The outer lane is the left lane (1st lane) and the inner lane the right lane
(2nd lane). Straight sides are split where a road joins, so lane-change pairs
line up one to one.
"""

from __future__ import annotations

from itertools import pairwise

from amode_map.lanes import SCHOOL_30, Registry
from amode_map.shapes import arc, line, taper

OUT, INN = 137.5, 332.5  # top / left lane centres from the board edge
ROUT, RINN = 2302.5, 2107.5  # right side lane centres
BOT, CARGO_Y = 2087.5, 1892.5  # bottom lane centre, unloading lane centre
TOP_X = (580.0, 1035.0, 1725.0, 1860.0)  # top side split points (west to east)
SIDE_Y = (580.0, 955.0, 1645.0, 1840.0)  # left / right side split points
HA, HB, HC, HD = 1600.0, 1380.0, 800.0, 580.0  # cargo lane: out, straight, back


def add_loop(reg: Registry) -> None:
    _sides(reg)
    _corners(reg)
    _bottom(reg)


def _sides(reg: Registry) -> None:
    _side(reg, 'top', 'loop_top', TOP_X, lambda v, c: ((v, c), 'tr'))
    _side(reg, 'right', 'loop_right', SIDE_Y, lambda v, c: ((c, v), 'br'))
    _side(reg, 'left', 'loop_left', SIDE_Y[::-1], lambda v, c: ((c, v), 'tl'))
    # Branches off the inner lanes into the roads (added in f17_roads).
    reg.lanelets['top_in_a'].successors.append('turn_top_to_n')
    reg.lanelets['right_in_a'].successors.append('turn_right_to_e')
    reg.lanelets['left_in_a'].successors.append('turn_left_to_w')


def _side(reg: Registry, side: str, road: str, splits, at) -> None:
    """Two parallel lanes split into parts a, b, c at the given positions."""
    centres = {'top': (OUT, INN), 'right': (ROUT, RINN), 'left': (OUT, INN)}[side]
    for part, (v0, v1) in zip('abc', pairwise(splits), strict=True):
        for lane, c in zip(('out', 'in'), centres, strict=True):
            (p0, corner), (p1, _) = at(v0, c), at(v1, c)
            nxt = f'{side}_{lane}_' + {'a': 'b', 'b': 'c'}.get(part, '')
            nxt = nxt if part != 'c' else f'{corner}_{lane}'
            reg.add(f'{side}_{lane}_{part}', road, line(p0, p1), (nxt,))
        reg.pair(f'{side}_out_{part}', f'{side}_in_{part}')


def _corners(reg: Registry) -> None:
    tl, tr = (580.0, 580.0), (1860.0, 580.0)
    reg.add('tl_out', 'loop_corner', arc(tl, 442.5, 180, 270), ('top_out_a',))
    reg.add('tl_in', 'loop_corner', arc(tl, 247.5, 180, 270), ('top_in_a',))
    reg.add('tr_out', 'loop_corner', arc(tr, 442.5, 270, 360), ('right_out_a',))
    reg.add('tr_in', 'loop_corner', arc(tr, 247.5, 270, 360), ('right_in_a',))
    # Bottom-right: two lanes merge into one; bottom-left: one splits into two.
    reg.add(
        'br_out',
        'loop_corner',
        arc((2055.0, 1840.0), 247.5, 0, 90),
        ('bottom_a',),
        'merge',
    )
    reg.add(
        'br_in',
        'loop_corner',
        arc((1860.0, 1840.0), 247.5, 0, 90),
        ('bottom_b',),
        'merge',
    )
    reg.add(
        'bl_out',
        'loop_corner',
        arc((385.0, 1840.0), 247.5, 90, 180),
        ('left_out_a',),
        'split',
    )
    reg.add(
        'bl_in',
        'loop_corner',
        arc((580.0, 1840.0), 247.5, 90, 180),
        ('left_in_a',),
        'split',
    )


def _bottom(reg: Registry) -> None:
    reg.add(
        'bottom_a', 'loop_bottom', line((2055.0, BOT), (1860.0, BOT)), ('bottom_b',)
    )
    reg.add(
        'bottom_b',
        'loop_bottom',
        line((1860.0, BOT), (HA, BOT)),
        ('bottom_c', 'cargo_in'),
        zone=SCHOOL_30,
    )
    reg.add(
        'bottom_c',
        'loop_bottom',
        line((HA, BOT), (HD, BOT)),
        ('bottom_d', 'bl_in'),
        zone=SCHOOL_30,
    )
    reg.add('bottom_d', 'loop_bottom', line((HD, BOT), (385.0, BOT)), ('bl_out',))
    reg.add(
        'cargo_in',
        'cargo',
        taper((HA, BOT), (HB, CARGO_Y)),
        ('cargo_lane',),
        'split',
        SCHOOL_30,
    )
    reg.add(
        'cargo_lane',
        'cargo',
        line((HB, CARGO_Y), (HC, CARGO_Y)),
        ('cargo_out',),
        zone=SCHOOL_30,
    )
    reg.add(
        'cargo_out',
        'cargo',
        taper((HC, CARGO_Y), (HD, BOT)),
        ('bottom_d', 'bl_in'),
        'merge',
        SCHOOL_30,
    )
