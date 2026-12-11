"""Cross-client artwork must stay registered to the shared F-17 map."""

import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from amode_map.city import layers, main
from amode_map.city_art import svg
from amode_map.city_roads import HATCH, PAINT, YELLOW, unloading
from amode_map.f17 import build
from amode_map.f17_features import STOP_LINES
from amode_map.f17_loop import BOX_X, YY
from amode_map.shapes import L


class CityMapTest(unittest.TestCase):
    def test_normal_map_excludes_the_entire_unloading_overlay(self) -> None:
        normal, active = layers(), layers(cargo=True)
        overlay = unloading()
        self.assertEqual(normal['road'].paths + overlay.paths, active['road'].paths)
        for key in ('props', 'zones'):
            self.assertEqual(normal[key].paths, active[key].paths)
        base = svg(*normal.values())
        self.assertNotIn(HATCH, base)
        for stroke in overlay.paths:
            self.assertNotIn(stroke.data, base)

    def test_guides_follow_the_actual_yard_turns_and_dock(self) -> None:
        lanes = build().lanelets
        guide = svg(unloading())
        for name in ('yard_in', 'yard_out'):
            x, y = lanes[name].piece.points[0]
            self.assertIn(f'M{x:.1f},{y:.1f}', guide)
        for x in BOX_X:
            for y in (YY - L / 2, YY + L / 2):
                self.assertIn(f'{x:.1f},{y:.1f}', guide)
        self.assertIn(HATCH, guide)

    def test_keep_intersection_uses_white_stops_and_yellow_dividers(self) -> None:
        floor = layers()
        bars = [p for p in floor['zones'].paths if p.width == 25 and p.color == PAINT]
        for _, ((x, y), (a, b)), *_ in STOP_LINES:
            path = f'M{x:.1f},{y:.1f} L{a:.1f},{b:.1f}'
            self.assertTrue(any(path in bar.data for bar in bars))
        dividers = ' '.join(p.data for p in floor['road'].paths if p.color == YELLOW)
        self.assertEqual(dividers.count('M'), 3)
        for point in ('1380.0,1005.0', '1085.0,1300.0', '1675.0,1300.0'):
            self.assertIn(point, dividers)

    def test_detailed_export_is_opt_in_for_unloading(self) -> None:
        for flags in ([], ['--unloading']):
            with (
                patch.object(sys, 'argv', ['city', *flags]),
                redirect_stdout(StringIO()) as out,
            ):
                main()
            self.assertEqual(
                out.getvalue().strip(), svg(*layers(cargo=bool(flags)).values())
            )
