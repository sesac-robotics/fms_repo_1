"""F-17 map definition for routing and both displays (mm from top left, y down).

Stops S1-S4 are provisional until the service team fixes their places.
Signal heads stand on the far right corner of each approach, where the
camera sees them 55-80 cm ahead of the stop line.
"""

from __future__ import annotations

MAP_ID, VERSION = 'amode-f17', '0.3.0'
W, H = 2440.0, 2225.0  # board extent
L, R = 195.0, 150.0  # lane width and inside curb radius
MARGIN = 40.0

# The inner and outer lane centrelines are half a lane from the curb.
OUT = MARGIN + L / 2
INN = OUT + L
ROUT, RINN, BOT = W - OUT, W - INN, H - OUT
LEFT_R, RIGHT_R = 1.5 * L, R + L / 2
WEST, EAST = INN + RIGHT_R, RINN - RIGHT_R
NORTH, SOUTH = INN + RIGHT_R, BOT - RIGHT_R

# Signalised T-junction and its four tangent lines.
BX0, NY = 1185.0, 1105.0  # upper-left corner
EX, SY = BX0 + 2 * L, NY + 2 * L
SB_X, NB_X = BX0 + L / 2, EX - L / 2
WB_Y, EB_Y = NY + L / 2, SY - L / 2
BRANCH_W, BRANCH_E = BX0 - R, EX + R
BRANCH_N, BRANCH_S = NY - R, SY + R
STOP_W, STOP_N, STOP_E = BRANCH_W + 20, BRANCH_N + 20, BRANCH_E - 20

# School zone ends and the cargo-only cart return crossing the lower island.
HA, HD = 1600.0, WEST
YY = (BRANCH_S + SOUTH) / 2
BOX_X = (1666.0, 1266.0, 924.0, 774.0)  # alignment, platform, exit
YARD_R = ROUT - BOX_X[0]
YARD_Y = YY - YARD_R
TOP_X = (WEST, BRANCH_W, BRANCH_E, EAST)
SIDE_Y = (NORTH, BRANCH_N, YARD_Y, BRANCH_S, SOUTH)


def rect(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


STOP_LINES = (
    # id, line end points, where the lane centre crosses it, travel direction,
    # lanelets the line crosses, signal
    (
        'SL-W',
        ((STOP_W, NY + L), (STOP_W, SY)),
        (STOP_W, EB_Y),
        (1, 0),
        ('x_w_e', 'x_w_n'),
        'TL-W',
    ),
    (
        'SL-N',
        ((BX0, STOP_N), (BX0 + L, STOP_N)),
        (SB_X, STOP_N),
        (0, 1),
        ('x_n_w', 'x_n_e'),
        'TL-N',
    ),
    (
        'SL-E',
        ((STOP_E, NY), (STOP_E, NY + L)),
        (STOP_E, WB_Y),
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
    ('CW-W', rect(BX0 - 100, NY, BX0 - 10, SY)),
    ('CW-E', rect(EX + 10, NY, EX + 100, SY)),
    ('CW-N', rect(BX0, NY - 100, EX, NY - 10)),
    ('CW-SCHOOL', rect(1700, BOT - L / 2, 1780, BOT + L / 2)),
)

ZONES = (
    # id, kind, outline
    ('ZONE-SCHOOL', 'school_30', rect(560, 2000, 1880, 2175)),
    ('ZONE-CARGO-ALIGN', 'cargo_align', rect(BOX_X[1], BRANCH_S, BOX_X[0], SOUTH)),
    ('ZONE-CARGO-EXIT', 'cargo_exit', rect(BOX_X[3], BRANCH_S, BOX_X[2], SOUTH)),
)

PLACES = (
    # id, kind, point, lanelet the vehicle stops on (None: off the lane graph)
    ('S1', 'stop', (800.0, WB_Y), 'w_wb_b'),
    ('S2', 'stop', (INN, 820.0), 'left_in_d'),
    ('S3', 'stop', (NB_X, 760.0), 'n_nb_b'),
    ('S4', 'stop', (1760.0, EB_Y), 'e_eb'),
    ('DEPOT', 'depot', (780.0, 555.0), None),
    *((f'P{i + 1}', 'parking_bay', (530.0 + 120 * i, 795.0), None) for i in range(4)),
    ('CARGO_LOAD', 'cargo_load', (1835.0, 760.0), None),
    ('CARGO_UNLOAD', 'cargo_unload', ((BOX_X[1] + BOX_X[2]) / 2, YY), 'yard_dock'),
)

AREAS = {
    # Outlines for places that are areas rather than points.
    'DEPOT': rect(430, 430, 1035, 680),
    **{f'P{i + 1}': rect(470 + 120 * i, 680, 590 + 120 * i, 910) for i in range(4)},
    'CARGO_LOAD': rect(1660, 662, 2010, 858),
    'CARGO_UNLOAD': rect(BOX_X[2], YY - 95, BOX_X[1], YY + 95),  # unloader 342 x 190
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
