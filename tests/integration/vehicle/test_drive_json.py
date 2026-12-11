"""Driving JSON to ROS. Uncorrelated or old observations cannot complete a leg."""

import json
import unittest

from amo_main_control.adapters.mock.trips import load_graph
from amo_msgs.msg import VehicleCommand
from amode_drive.ros.taxi import Taxi
from builtin_interfaces.msg import Time

NS = 1_800_000_000_000_000_000


class DriveJSON(unittest.TestCase):
    def setUp(self):
        self.graph = load_graph()
        self.taxi = Taxi(self.graph, 1, 'abc', 'DEPOT')
        self.pickup = VehicleCommand(
            vehicle_id=1,
            epoch='abc',
            command_id=3,
            dispatch_id=2,
            type='MOVE_TO',
            target_kind='PICKUP',
            target_place_key='S1',
            valid_until=Time(sec=NS // 10**9 + 10),
        )

    def test_session_deadline_and_replay(self):
        with self.assertRaises(ValueError):
            self.taxi.accept(self.pickup, NS + 10**10)
        self.pickup.epoch = 'old'
        with self.assertRaises(ValueError):
            self.taxi.accept(self.pickup, NS)
        self.pickup.epoch = 'abc'
        mission = json.loads(self.taxi.accept(self.pickup, NS))
        self.assertEqual(
            mission['stops'], [list(self.graph.access(k)) for k in ('DEPOT', 'S1')]
        )
        with self.assertRaises(ValueError):
            self.taxi.accept(self.pickup, NS)

    def test_observed_arrival_requires_correct_mission_pose_and_time(self):
        self.taxi.accept(self.pickup, NS)
        lane, s = self.graph.access('S1')
        x, y, _ = self.graph.lanes[lane].at(s)
        sample = dict(
            mission='abc-3',
            mapId=self.graph.map_id,
            mapVersion=self.graph.version,
            xM=x,
            yM=y,
            odom_stale=False,
            observedNs=NS + 2,
            state='arrived',
            speedMps=0.0,
        )

        def feed(**changes):
            return self.taxi.observe(json.dumps(sample | changes), NS + 3)

        with self.assertRaises(ValueError):
            feed()
        events = feed(state='drive', speedMps=0.1, observedNs=NS + 1)
        self.assertEqual([e.type for e in events], ['STATE_CHANGED', 'DEPARTED'])
        for update in (
            dict(mission='abc-1'),
            dict(odom_stale=True),
            dict(speedMps=0.2),
            dict(xM=x + 1),
            dict(mapVersion='v0.2'),
            dict(observedNs=NS),
            dict(observedNs=NS + 4),
        ):
            with self.subTest(update=update), self.assertRaises(ValueError):
                feed(**update)
        (event,) = feed()
        self.assertEqual(
            (event.type, event.command_id, event.place_key), ('ARRIVED', 3, 'S1')
        )
        with self.assertRaises(ValueError):
            feed()
