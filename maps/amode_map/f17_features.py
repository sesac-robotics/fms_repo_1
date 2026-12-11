"""F-18 map features other than lanes, in the drawing frame (mm, y down).

No depot building, parking bays or cargo areas: those are shown on their own
boards. Ten kerbside stops S1-S10, each in front of a named building, give
dispatch and route planning real choices; DEPOT is an open waiting area.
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
)

PLACES = (
    # id, kind, point, lanelet the vehicle stops on (None: off the lane graph).
    # Every stop is at the right kerb of its lane, in front of its building.
    ('S1', 'stop', (800.0, 1202.5), 'w_wb_b'),
    ('S2', 'stop', (332.5, 820.0), 'left_in_d'),
    ('S3', 'stop', (1477.5, 760.0), 'n_nb_b'),
    ('S4', 'stop', (1760.0, 1397.5), 'e_eb'),
    ('S5', 'stop', (800.0, 332.5), 'top_in_a'),
    ('S6', 'stop', (1282.5, 760.0), 'n_sb'),
    ('S7', 'stop', (2107.5, 760.0), 'right_in_a'),
    ('S8', 'stop', (1100.0, 2087.5), 'bottom_c'),
    ('S9', 'stop', (800.0, 1397.5), 'w_eb'),
    ('S10', 'stop', (2107.5, 1745.0), 'right_in_d'),
    ('DEPOT', 'depot', (1770.0, 970.0), None),  # Where idle vehicles wait and charge.
)

NAMES = {
    # Display names (Korean, as on the board).
    'S1': '주민센터',
    'S2': '병원',
    'S3': '지하철역',
    'S4': '마트',
    'S5': '시청',
    'S6': '도서관',
    'S7': '경찰서',
    'S8': '학교',
    'S9': '아파트',
    'S10': '공원',
    'DEPOT': '차량 대기소',
}

AREAS = {
    # Outlines for places that are areas rather than points.
    'DEPOT': rect(1640, 900, 1900, 1040),
}

BUILDINGS = (
    ('B-NW', 'building', rect(10, 10, 160, 160)),
    ('B-NE', 'building', rect(W - 160, 10, W - 10, 160)),
    ('B-SW', 'building', rect(10, H - 100, 100, H - 10)),
    ('B-SE', 'building', rect(W - 100, H - 100, W - 10, H - 10)),
    # One building per stop, at least 150 mm from every lane centre.
    ('B-S1', 'community_center', rect(660, 930, 940, 1045)),
    ('B-S2', 'hospital', rect(490, 720, 700, 920)),
    ('B-S3', 'subway_station', rect(1640, 680, 1800, 840)),
    ('B-S4', 'mart', rect(1650, 1560, 1870, 1680)),
    ('B-S5', 'city_hall', rect(690, 490, 910, 620)),
    ('B-S6', 'library', rect(960, 680, 1125, 840)),
    ('B-S7', 'police_station', rect(1830, 690, 1950, 830)),
    ('B-S8', 'school', rect(950, 1790, 1250, 1930)),
    ('B-S9', 'apartment', rect(660, 1560, 940, 1700)),
)

TREES = ((1900.0, 1750.0), (1820.0, 1850.0), (1780.0, 1760.0))  # The park (S10).
TREE_RADIUS = 32.0

SIGNS = (
    ('SIGN-30', 'speed_30', (1890.0, 1920.0)),
    ('SIGN-50', 'speed_50', (540.0, 1900.0)),
)

# U-shaped wall along the board's left, top and right edges (bottom open).
WALL = ((0.0, H), (0.0, 0.0), (W, 0.0), (W, H))
