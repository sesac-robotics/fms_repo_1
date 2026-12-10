"""Routes on the F-17 lane graph."""

import math
import unittest

from amode_map.export import to_dict
from amode_map.graph import RoadGraph
from amode_map.route import (
    NoRoute,
    change_now,
    crossings,
    plan,
    plan_via,
    position,
)

STOPS = ('S1', 'S2', 'S3', 'S4', 'DEPOT')


class RouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.graph = RoadGraph(to_dict())

    def route(self, a: str, b: str, closed=frozenset()):
        return plan(self.graph, self.graph.access(a), self.graph.access(b), closed)

    def test_every_place_reaches_every_other(self) -> None:
        for a in STOPS:
            for b in STOPS:
                if a != b:
                    r = self.route(a, b)
                    self.assertGreater(r.length, 0.0, (a, b))
                    self.assertLess(r.length, 8.0, (a, b))

    def test_route_is_continuous_and_ends_at_the_place(self) -> None:
        r = self.route('S2', 'S3')
        gaps = [math.dist(p, q) for p, q in zip(r.points, r.points[1:], strict=False)]
        self.assertLess(max(gaps), 0.05)
        end = position(r, r.length)
        self.assertLess(math.dist(end[:2], self.graph.places['S3'][0]), 1e-6)

    def test_junction_turns_and_stop_lines_are_reported(self) -> None:
        r = self.route('S4', 'S3')  # Round the loop, then west road and left turn.
        kinds = [m.kind for m in r.maneuvers]
        self.assertIn('left', kinds)
        self.assertEqual([line for _, line in crossings(r, self.graph)], ['SL-W'])
        left = next(m for m in r.maneuvers if m.kind == 'left')
        self.assertAlmostEqual(left.at_m, crossings(r, self.graph)[0][0], delta=0.01)

    def test_closed_lane_is_avoided_by_changing_lane(self) -> None:
        r = self.route('S2', 'S3', frozenset({'top_in_b'}))
        self.assertNotIn('top_in_b', [leg.lane for leg in r.legs])
        kinds = [m.kind for m in r.maneuvers]
        self.assertIn('change_left', kinds)
        self.assertIn('change_right', kinds)

    def test_closing_the_only_way_fails(self) -> None:
        with self.assertRaises(NoRoute):
            self.route('S1', 'S4', frozenset({'turn_w_to_left'}))

    def test_locate_respects_heading(self) -> None:
        # The middle of the west road: eastbound below, westbound above.
        lane, _, _ = self.graph.locate((0.8, 1.0225), heading=math.pi)
        self.assertEqual(lane, 'w_wb_b')
        lane, _, _ = self.graph.locate((0.8, 0.8275), heading=0.0)
        self.assertEqual(lane, 'w_eb')

    def test_held_start_changes_lane_later(self) -> None:
        start, goal = ('left_in_b', 0.1), ('left_out_d', 0.35)
        held = plan(self.graph, start, goal, change_at_start=False)
        self.assertEqual(held.maneuvers[0].kind, 'change_left')
        self.assertGreater(held.maneuvers[0].at_m, 0.5)

    def test_via_points_are_visited_in_order(self) -> None:
        stops = [('top_in_a', 0.05), ('x_n_w', 0.2), ('top_in_a', 0.3), ('e_eb', 0.2)]
        r = plan_via(self.graph, stops)
        kinds = [m.kind for m in r.maneuvers]
        self.assertLess(kinds.index('right'), kinds.index('left'))
        self.assertEqual([x for _, x in crossings(r, self.graph)], ['SL-N'])
        gaps = [math.dist(p, q) for p, q in zip(r.points, r.points[1:], strict=False)]
        self.assertLess(max(gaps), 0.4)

    def test_change_now_starts_with_the_change(self) -> None:
        r = change_now(self.graph, ('top_out_b', 0.1), 'right', ('top_in_c', 0.1))
        self.assertEqual(r.maneuvers[0].kind, 'change_right')
        self.assertAlmostEqual(r.maneuvers[0].at_m, 0.0)
        with self.assertRaises(NoRoute):
            change_now(self.graph, ('top_out_b', 0.1), 'left', ('top_in_c', 0.1))

    def test_only_cargo_routes_use_the_unloading_yard(self) -> None:
        yard = self.graph.cargo_lanes
        self.assertEqual(
            yard, {'yard_in', 'yard_align', 'yard_dock', 'yard_leave', 'yard_out'}
        )
        through = plan(self.graph, ('right_out_a', 0.1), ('left_out_d', 0.1))
        self.assertFalse(yard & {leg.lane for leg in through.legs})
        unload = plan(
            self.graph, ('right_out_a', 0.1), self.graph.access('CARGO_UNLOAD')
        )
        self.assertEqual(
            [leg.lane for leg in unload.legs][-4:],
            ['right_out_b', 'yard_in', 'yard_align', 'yard_dock'],
        )
        out = plan(self.graph, ('yard_dock', 0.2), ('left_out_d', 0.1))
        self.assertIn('yard_out', [leg.lane for leg in out.legs])


if __name__ == '__main__':
    unittest.main()
