"""Test roads: pieces of the F-17 map to tape or print before the full board.

Each road is a rectangle of the shared map (metres, lower-left origin, y up).
The map is cut to it: lanelets are clipped at the edges, and stop lines and
signals outside are dropped. The cut keeps the board coordinates, so a test
road is the same floor as that part of the board.

    python -m amode_drive.testroads --out /tmp/roads   # one JSON map per road
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path

from amode_drive.geometry import Point
from amode_drive.plan import DriveMap

Rect = tuple[float, float, float, float]  # x0, y0, x1, y1 in metres


@dataclass(frozen=True, slots=True)
class Road:
    key: str
    skills: str
    title: str
    rect: Rect


ROADS = {
    r.key: r
    for r in (
        Road('R1', '1', 'Left side and top-left corner, both lanes', (0.0, 0.95, 1.1, 2.225)),
        Road('R2', '2', 'North approach, stop line, right and left turns', (0.75, 0.62, 1.9, 1.75)),
        Road('R3', '3', 'West approach through the signal', (0.5, 0.62, 1.95, 1.2)),
        Road('R4', '3', 'Bottom straight: school zone 30, then 50', (0.3, 0.0, 2.14, 0.4)),
        Road('R5', '4, 5', 'Top side, two lanes', (0.5, 1.75, 1.95, 2.225)),
    )
}  # fmt: skip


def _inside(p: Point, r: Rect) -> bool:
    return r[0] <= p[0] <= r[2] and r[1] <= p[1] <= r[3]


def _edge(a: Point, b: Point, r: Rect) -> Point:
    """Point where segment a (inside) to b (outside) leaves the rectangle."""
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        p = (a[0] + (b[0] - a[0]) * mid, a[1] + (b[1] - a[1]) * mid)
        lo, hi = (mid, hi) if _inside(p, r) else (lo, mid)
    return a[0] + (b[0] - a[0]) * lo, a[1] + (b[1] - a[1]) * lo


def clip(points: list[Point], r: Rect) -> list[Point]:
    """Longest run of the polyline inside the rectangle, cut at its edges."""
    best: list[Point] = []
    run: list[Point] = []
    for i, p in enumerate(points):
        if _inside(p, r):
            if not run and i > 0:
                run.append(_edge(p, points[i - 1], r))
            run.append(p)
            continue
        if run:
            run.append(_edge(points[i - 1], p, r))
            best, run = max(best, run, key=_length), []
    best = max(best, run, key=_length)
    return best if _length(best) > 0.02 else []


def _length(pts: list[Point]) -> float:
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:], strict=False))


def cut(doc: dict, road: Road) -> dict:
    """The map document cut to one test road."""
    lanes = []
    for lane in doc['lanelets']:
        pts = clip([tuple(p) for p in lane['points']], road.rect)
        if pts:
            lanes.append({**lane, 'points': [list(p) for p in pts]})
    kept = {lane['id']: lane for lane in lanes}
    for lane in lanes:
        end = lane['points'][-1]
        lane['successors'] = [
            k for k in lane['successors']
            if k in kept and math.dist(end, kept[k]['points'][0]) < 0.005
        ]  # fmt: skip
        for side in ('change_left', 'change_right'):
            if lane.get(side) not in kept:
                lane[side] = None
    lines = [
        s for s in doc['stop_lines']
        if set(s['lanelets']) & set(kept) and all(_inside(p, road.rect) for p in s['points'])
    ]  # fmt: skip
    names = {s['id'] for s in lines}
    return {
        **doc,
        'map_id': f'{doc["map_id"]}-test-{road.key}',
        'test_road': {'key': road.key, 'title': road.title, 'rect_m': road.rect},
        'lanelets': lanes,
        'stop_lines': lines,
        'signals': [s for s in doc['signals'] if s['stop_line'] in names],
        'places': [],
    }


def drive_map(key: str, doc: dict | None = None) -> DriveMap:
    if doc is None:
        from amode_map.export import to_dict

        doc = to_dict()
    return DriveMap(cut(doc, ROADS[key]))


def localize(full: DriveMap, part: DriveMap, stops) -> list[tuple[str, float]]:
    """Stops given on the full map, as (lane, metres) on the cut map's lanes."""
    out = []
    for lane_id, s in stops:
        p = full.graph.lanes[lane_id].at(s)[:2]
        out.append((lane_id, part.graph.lanes[lane_id].project(p)[0]))
    return out


def prepare(scenario, doc: dict | None = None):
    """(map, ego stops, actor stops) for a scenario, on its test road if any."""
    if doc is None:
        from amode_map.export import to_dict

        doc = to_dict()
    full = DriveMap(doc)
    if not scenario.road:
        return full, list(scenario.stops), [list(a.stops) for a in scenario.actors]
    part = DriveMap(cut(doc, ROADS[scenario.road]))
    actors = [localize(full, part, a.stops) for a in scenario.actors]
    return part, localize(full, part, scenario.stops), actors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', required=True, help='folder for R1.json ... R5.json')
    args = ap.parse_args(argv)
    from amode_map.export import to_dict

    doc, out = to_dict(), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for key, road in ROADS.items():
        part = cut(doc, road)
        (out / f'{key}.json').write_text(json.dumps(part, indent=1))
        w, h = road.rect[2] - road.rect[0], road.rect[3] - road.rect[1]
        print(f'{key} {w:.2f} x {h:.2f} m, {len(part["lanelets"])} lanelets')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
