"""Two isolated Jazzy nodes. No actuator topics and no classroom services."""

import os
import time
import unittest
import uuid
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta

from amo_main_control.adapters.mock.trips import LaneRoutes, load_graph
from amo_main_control.adapters.ros.vehicle_wire import (
    command_message,
    event_report,
    register_vehicle,
    result_report,
    status_report,
)
from amo_main_control.application.fms import Fms
from amo_main_control.domain.enums import CommandStatus, VehicleState
from amo_msgs.msg import CommandResult, VehicleCommand, VehicleEvent, VehicleStatus
from amo_msgs.srv import RegisterVehicle
from builtin_interfaces.msg import Time
from rclpy.context import Context
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy

_NOW = datetime(2026, 12, 11, tzinfo=UTC)
_AGE = timedelta(seconds=1)


class _Publisher:
    publisher = None

    def send(self, command):
        assert self.publisher is not None
        self.publisher.publish(command_message(command, now=_NOW))


@unittest.skipUnless(
    os.getenv('ROS_AUTOMATIC_DISCOVERY_RANGE') == 'LOCALHOST',
    'Run with ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST',
)
class LocalTransport(unittest.TestCase):
    def setUp(self):
        cleanup = self.enterContext(ExitStack())
        ctx = Context()
        ctx.init(args=[], domain_id=97)
        cleanup.callback(ctx.shutdown)
        namespace = f'/contract_{uuid.uuid4().hex}/amo'
        self.executor = SingleThreadedExecutor(context=ctx)
        cleanup.callback(self.executor.shutdown)
        self.nodes = []
        for name in ('control', 'fake_vehicle'):
            node = Node(
                name, namespace=namespace, context=ctx, use_global_arguments=False
            )
            cleanup.callback(node.destroy_node)
            self.executor.add_node(node)
            cleanup.callback(self.executor.remove_node, node)
            self.nodes.append(node)

    def _until(self, done):
        deadline = time.monotonic() + 5
        while not done():
            self.assertLess(
                time.monotonic(), deadline, 'ROS discovery or response timed out'
            )
            self.executor.spin_once(timeout_sec=0.05)

    def test_handshake_and_pickup(self):
        control, car = self.nodes
        graph = load_graph()
        commands = []
        link = _Publisher()
        fms = Fms(link, LaneRoutes(graph, 0.1), lambda: _NOW)
        vehicle = fms.add_vehicle('TEST-01')
        path = f'vehicle_{vehicle.id}/cmd'
        cmd = control.create_publisher(VehicleCommand, path, 10)
        link.publisher = cmd
        car.create_subscription(VehicleCommand, path, commands.append, 10)

        def register(request, response):
            return register_vehicle(request, fms.links)

        control.create_service(RegisterVehicle, 'register', register)
        client = car.create_client(RegisterVehicle, 'register')
        self.assertTrue(client.wait_for_service(timeout_sec=5))
        future = client.call_async(
            RegisterVehicle.Request(vehicle_no='TEST-01', state='IDLE')
        )
        self._until(future.done)
        identity = dict(
            vehicle_id=future.result().vehicle_id, epoch=future.result().epoch
        )
        self.assertEqual(identity['vehicle_id'], vehicle.id)
        stamp = Time(sec=int(_NOW.timestamp()))

        def connect(cls, topic, qos, decode, handle):
            def receive(msg):
                handle(decode(msg, now=_NOW, max_age=_AGE))

            path = f'vehicle_{vehicle.id}/{topic}'
            control.create_subscription(cls, path, receive, qos)
            return car.create_publisher(cls, path, qos)

        results = connect(
            CommandResult,
            'cmd_result',
            10,
            result_report,
            fms.reports.on_command_result,
        )
        events = connect(VehicleEvent, 'event', 50, event_report, fms.reports.on_event)
        samples = connect(
            VehicleStatus,
            'status',
            QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT),
            status_report,
            fms.reports.on_status,
        )
        self._until(
            lambda: all(
                p.get_subscription_count() for p in (cmd, results, events, samples)
            )
        )
        (x, y), _ = graph.places['S3']
        samples.publish(
            VehicleStatus(
                **identity,
                seq=1,
                state='IDLE',
                battery_pct=90.0,
                observed_at=stamp,
                x_m=x,
                y_m=y,
            )
        )
        self._until(lambda: vehicle.battery.percent is not None)
        fms.rides.request_ride(1, 'ros', 'S1', 'S2')
        self._until(lambda: len(commands) == 1)
        move = commands[0]
        self.assertEqual((move.target_kind, move.target_place_key), ('PICKUP', 'S1'))
        results.publish(
            CommandResult(
                **identity,
                command_id=move.command_id,
                seq=1,
                result='ACCEPTED',
                stamp=stamp,
            )
        )
        self._until(
            lambda: fms.store.commands[move.command_id].status == CommandStatus.ACCEPTED
        )
        self.assertEqual(vehicle.state, VehicleState.IDLE)
        fields = dict(
            identity,
            dispatch_id=move.dispatch_id,
            command_id=move.command_id,
            occurred_at=stamp,
        )
        events.publish(
            VehicleEvent(
                **fields,
                seq=1,
                event_key='state',
                type='STATE_CHANGED',
                state_from='IDLE',
                state_to='TO_PICKUP',
            )
        )
        events.publish(
            VehicleEvent(**fields, seq=2, event_key='depart', type='DEPARTED')
        )
        events.publish(
            VehicleEvent(
                **fields, seq=3, event_key='arrive', type='ARRIVED', place_key='S1'
            )
        )
        self._until(lambda: len(commands) == 2)
        self.assertEqual(commands[-1].wait_mode, 'WAIT_BOARDING')
