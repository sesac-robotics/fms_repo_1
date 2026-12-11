"""General-purpose streets and stops from the validated navigation map.

Coordinates in the input are metres from the lower left. The drawing uses
millimetres from the upper left, just like the detailed FMS layers.
"""

from typing import Any

from amode_map.city_art import Artwork
from amode_map.lanes import ALL
from amode_map.shapes import H, L, W

GROUND = '#e7efe9'
CURB = '#c7d6d1'
STREET = '#ffffff'


def metadata(document: dict[str, Any]) -> dict[str, Any]:
    """Return only the frame, revision and display sites needed for live markers."""
    return {
        'map_id': document['map_id'],
        'version': document['version'],
        'frame': document['frame'],
        'places': [
            {key: place[key] for key in ('id', 'kind', 'point')}
            for place in document['places']
            if place['kind'] in {'stop', 'depot', 'cargo_load', 'cargo_unload'}
        ],
    }


def overview(document: dict[str, Any]) -> Artwork:
    """Combine adjacent public lanes into one street. Omit operational markings."""
    art = Artwork(round_ends=True)
    art.box(0, 0, W, H, GROUND)
    for prop in document['props']:
        if prop['kind'] == 'tree':
            x, y = prop['point']
            art.disk(x * 1000, H - y * 1000, prop['radius_m'] * 1000, '#bdddc6')
        elif prop.get('polygon'):
            corners = [(x * 1000, H - y * 1000) for x, y in prop['polygon']]
            art.line([*corners, corners[0]], '#d0ded6', 12)
            art.path(
                'M' + ' L'.join(f'{x:.1f},{y:.1f}' for x, y in corners) + ' Z',
                '#d7e4dd',
            )

    streets = []
    for lane in document['lanelets']:
        if lane['access'] != ALL:
            continue
        points = [(x * 1000, H - y * 1000) for x, y in lane['points']]
        streets.append(points)
        if lane['road'] == 'link':
            # Fill the inside of a right-angle turn where two streets meet.
            # A pair of curved centrelines alone leaves a false traffic island.
            (x, y), (a, b) = points[:2]
            u, v = points[-1]
            corner = (u, y) if abs(a - x) > abs(b - y) else (x, v)
            streets.append([(x, y), corner, (u, v)])
    # Paint every curb first, then overlap adjacent lanes by a few millimetres
    # to cover shared edges and avoid seams at small screen sizes.
    for width, color in ((L + 26, CURB), (L + 6, STREET)):
        for points in streets:
            art.line(points, color, width)
    return art
