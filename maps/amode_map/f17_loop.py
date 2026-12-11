"""F-17 outer loop: one-way clockwise, two lanes on the left, top and right
sides and one lane along the bottom, and the cargo unloading yard in the lower
island (work in progress, drawing amode-map-F17-yard-wip).

The outer lane is the left lane (1st lane) and the inner lane the right lane
(2nd lane). Straight sides are split where a road joins, so lane-change pairs
line up one to one.
"""

from __future__ import annotations

from itertools import pairwise

from amode_map.f17_features import (
    BOT,
    BOX_X,
    EAST,
    HA,
    HD,
    INN,
    NORTH,
    OUT,
    RIGHT_R,
    RINN,
    ROUT,
    SIDE_Y,
    SOUTH,
    TOP_X,
    WEST,
    YARD_R,
    YARD_Y,
    YY,
    L,
)
from amode_map.lanes import CARGO, SCHOOL_30, Registry
from amode_map.shapes import arc, line


def add_loop(reg: Registry) -> None:
    _sides(reg)
    _corners(reg)
    _bottom(reg)
    _yard(reg)


def _sides(reg: Registry) -> None:
    _side(reg, 'top', 'loop_top', TOP_X, lambda v, c: ((v, c), 'tr'))  # a, b, c
    _side(reg, 'right', 'loop_right', SIDE_Y, lambda v, c: ((c, v), 'br'))
    _side(reg, 'left', 'loop_left', SIDE_Y[::-1], lambda v, c: ((c, v), 'tl'))
    # Branches off the inner lanes into the roads (added in f17_roads).
    reg.lanelets['top_in_a'].successors.append('turn_top_to_n')
    reg.lanelets['right_in_a'].successors.append('turn_right_to_e')
    reg.lanelets['left_in_a'].successors.append('turn_left_to_w')


def _side(reg: Registry, side: str, road: str, splits, at) -> None:
    """Two parallel lanes split into parts a, b, c, ... at the given positions."""
    centres = {'top': (OUT, INN), 'right': (ROUT, RINN), 'left': (OUT, INN)}[side]
    parts = 'abcd'[: len(splits) - 1]
    for i, (v0, v1) in enumerate(pairwise(splits)):
        part = parts[i]
        for lane, c in zip(('out', 'in'), centres, strict=True):
            (p0, corner), (p1, _) = at(v0, c), at(v1, c)
            last = i == len(parts) - 1
            nxt = f'{corner}_{lane}' if last else f'{side}_{lane}_{parts[i + 1]}'
            reg.add(f'{side}_{lane}_{part}', road, line(p0, p1), (nxt,))
        reg.pair(f'{side}_out_{part}', f'{side}_in_{part}')


def _corners(reg: Registry) -> None:
    tl, tr = (WEST, NORTH), (EAST, NORTH)
    reg.add('tl_out', 'loop_corner', arc(tl, RIGHT_R + L, 180, 270), ('top_out_a',))
    reg.add('tl_in', 'loop_corner', arc(tl, RIGHT_R, 180, 270), ('top_in_a',))
    reg.add('tr_out', 'loop_corner', arc(tr, RIGHT_R + L, 270, 360), ('right_out_a',))
    reg.add('tr_in', 'loop_corner', arc(tr, RIGHT_R, 270, 360), ('right_in_a',))
    # Bottom-right: two lanes merge into one; bottom-left: one splits into two.
    reg.add(
        'br_out',
        'loop_corner',
        arc((EAST + L, SOUTH), RIGHT_R, 0, 90),
        ('bottom_a',),
        'merge',
    )
    reg.add(
        'br_in',
        'loop_corner',
        arc((EAST, SOUTH), RIGHT_R, 0, 90),
        ('bottom_b',),
        'merge',
    )
    reg.add(
        'bl_out',
        'loop_corner',
        arc((WEST - L, SOUTH), RIGHT_R, 90, 180),
        ('left_out_a',),
        'split',
    )
    reg.add(
        'bl_in',
        'loop_corner',
        arc((580.0, SOUTH), RIGHT_R, 90, 180),
        ('left_in_a',),
        'split',
    )


def _bottom(reg: Registry) -> None:
    reg.add(
        'bottom_a', 'loop_bottom', line((EAST + L, BOT), (EAST, BOT)), ('bottom_b',)
    )
    reg.add(
        'bottom_b',
        'loop_bottom',
        line((EAST, BOT), (HA, BOT)),
        ('bottom_c',),
        zone=SCHOOL_30,
    )
    reg.add(
        'bottom_c',
        'loop_bottom',
        line((HA, BOT), (HD, BOT)),
        ('bottom_d', 'bl_in'),
        zone=SCHOOL_30,
    )
    reg.add('bottom_d', 'loop_bottom', line((HD, BOT), (WEST - L, BOT)), ('bl_out',))


def _yard(reg: Registry) -> None:
    """Cargo only: right outer lane -> align -> unloader -> leave -> left outer lane."""
    reg.lanelets['right_out_b'].successors.append('yard_in')
    x0, x1, x2, x3 = BOX_X
    parts = (
        ('yard_in', arc((x0, YARD_Y), YARD_R, 0, 90), 'split'),
        ('yard_align', line((x0, YY), (x1, YY)), 'lane'),
        ('yard_dock', line((x1, YY), (x2, YY)), 'lane'),
        ('yard_leave', line((x2, YY), (x3, YY)), 'lane'),
        ('yard_out', arc((x3, YARD_Y), YARD_R, 90, 180), 'merge'),
    )
    for (lane_id, piece, move), nxt in zip(
        parts, [*(p[0] for p in parts[1:]), 'left_out_c'], strict=True
    ):
        reg.add(lane_id, 'yard', piece, (nxt,), move, SCHOOL_30, CARGO)
