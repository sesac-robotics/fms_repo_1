"""F-17 map features other than lanes, in the drawing frame (mm, y down).

Stops S1-S4 are provisional until the service team fixes their places.
Signal heads stand on the far right corner of each approach, where the
camera sees them 55-80 cm ahead of the stop line.
"""

from __future__ import annotations

from amode_map.shapes import H, W


def rect(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


STOP_LINES = (
    # id, line end points, where the lane centre crosses it, travel direction,
    # lanelets the line crosses, signal
    (
        'SL-W',
        ((1055.0, 1300.0), (1055.0, 1495.0)),
        (1055.0, 1397.5),
        (1, 0),
        ('x_w_e', 'x_w_n'),
        'TL-W',
    ),
    (
        'SL-N',
        ((1185.0, 975.0), (1380.0, 975.0)),
        (1282.5, 975.0),
        (0, 1),
        ('x_n_w', 'x_n_e'),
        'TL-N',
    ),
    (
        'SL-E',
        ((1705.0, 1105.0), (1705.0, 1300.0)),
        (1705.0, 1202.5),
        (-1, 0),
        ('x_e_w', 'x_e_n'),
        'TL-E',
    ),
)

SIGNALS = (
    # id, approach, stop line, head, pole (None: pole under the head)
    ('TL-W', 'west', 'SL-W', (1600.0, 1550.0), None),
    ('TL-N', 'north', 'SL-N', (1240.0, 1547.5), None),
    ('TL-E', 'east', 'SL-E', (1132.0, 1052.0), (1102.0, 1022.0)),
)

# The two-phase signal controller (signal_latest phases) drives the heads:
# the north road on its NORTH phases, the west-east road on its EAST phases.
# The west approach's left turn is permissive: it yields to eastern traffic.
HEAD_PHASES = {
    'TL-N': ('NORTH_GREEN', 'NORTH_YELLOW'),
    'TL-W': ('EAST_GREEN', 'EAST_YELLOW'),
    'TL-E': ('EAST_GREEN', 'EAST_YELLOW'),
}

CROSSWALKS = (
    ('CW-W', rect(1085, 1105, 1175, 1495)),
    ('CW-E', rect(1585, 1105, 1675, 1495)),
    ('CW-N', rect(1185, 1005, 1575, 1095)),
    ('CW-SCHOOL', rect(1700, 1990, 1780, 2185)),
)

ZONES = (
    # id, kind, outline
    ('ZONE-SCHOOL', 'school_30', rect(560, 2000, 1880, 2175)),
    ('ZONE-CARGO-ALIGN', 'cargo_align', rect(1266, 1645, 1666, 1840)),
    ('ZONE-CARGO-EXIT', 'cargo_exit', rect(774, 1645, 924, 1840)),
)

PLACES = (
    # id, kind, point, lanelet the vehicle stops on (None: off the lane graph)
    ('S1', 'stop', (800.0, 1202.5), 'w_wb_b'),
    ('S2', 'stop', (332.5, 820.0), 'left_in_d'),
    ('S3', 'stop', (1477.5, 760.0), 'n_nb_b'),
    ('S4', 'stop', (1760.0, 1397.5), 'e_eb'),
    ('DEPOT', 'depot', (780.0, 555.0), None),
    *((f'P{i + 1}', 'parking_bay', (530.0 + 120 * i, 795.0), None) for i in range(4)),
    ('CARGO_LOAD', 'cargo_load', (1835.0, 760.0), None),
    ('CARGO_UNLOAD', 'cargo_unload', (1095.0, 1742.5), 'yard_dock'),
)

AREAS = {
    # Outlines for places that are areas rather than points.
    'DEPOT': rect(430, 430, 1035, 680),
    **{f'P{i + 1}': rect(470 + 120 * i, 680, 590 + 120 * i, 910) for i in range(4)},
    'CARGO_LOAD': rect(1660, 662, 2010, 858),
    'CARGO_UNLOAD': rect(924, 1647.5, 1266, 1837.5),  # unloader 342 x 190
}

BUILDINGS = (
    ('B-NW', 'building', rect(10, 10, 160, 160)),
    ('B-NE', 'building', rect(W - 160, 10, W - 10, 160)),
    ('B-SW', 'building', rect(10, H - 100, 100, H - 10)),
    ('B-SE', 'building', rect(W - 100, H - 100, W - 10, H - 10)),
    ('WAREHOUSE', 'warehouse', rect(1680, 500, 1900, 600)),
    ('SERVICE', 'charging_service', rect(600, 950, 900, 1050)),
)

TREES = ((1820.0, 980.0), (1065.0, 800.0))  # Island trees moved out for the yard.
TREE_RADIUS = 32.0

SIGNS = (
    ('SIGN-30', 'speed_30', (1890.0, 1920.0)),
    ('SIGN-50', 'speed_50', (540.0, 1900.0)),
)

# U-shaped wall along the board's left, top and right edges (bottom open).
WALL = ((0.0, H), (0.0, 0.0), (W, 0.0), (W, H))
