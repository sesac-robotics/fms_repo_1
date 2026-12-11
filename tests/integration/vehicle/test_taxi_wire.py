"""Exercise generated Jazzy messages against the FMS, without a vehicle or DDS."""

import json
import unittest
from datetime import UTC, datetime, timedelta

from amo_admin.model import parse
from amo_admin.net.frame import decode_response
from amo_main_control.adapters.mock.trips import LaneRoutes, load_graph
from amo_main_control.adapters.ros.vehicle_wire import (
    command_message,
    event_report,
    register_vehicle,
    result_report,
    status_report,
)
from amo_main_control.adapters.tcp.frame import response_frame
from amo_main_control.application.fms import Fms
from amo_main_control.application.snapshot import MemoryOperations
from amo_main_control.domain.enums import (
    CheckKind,
    CheckResult,
    RequestStatus,
    ResultCode,
)
from amo_msgs.msg import CommandResult, VehicleCommand, VehicleEvent, VehicleStatus
from amo_msgs.srv import RegisterVehicle
from builtin_interfaces.msg import Time
from rclpy.serialization import deserialize_message, serialize_message

NOW = datetime(2026, 12, 11, tzinfo=UTC)
STAMP = Time(sec=int(NOW.timestamp()), nanosec=123)
AGE = timedelta(seconds=2)


def _wire(message):
    return deserialize_message(serialize_message(message), type(message))


class _Outbox:
    def __init__(self):
        self.commands = []

    def send(self, command):
        self.commands.append(_wire(command_message(command, now=NOW)))


class TaxiWire(unittest.TestCase):
    def setUp(self):
        self.out = _Outbox()
        self.graph = load_graph()
        self.fms = Fms(self.out, LaneRoutes(self.graph, 0.1), lambda: NOW)
        self.fms.add_vehicle('TEST-01')
        request = RegisterVehicle.Request(vehicle_no='TEST-01', state='IDLE')
        response = _wire(register_vehicle(_wire(request), self.fms.links))
        self.identity = dict(vehicle_id=response.vehicle_id, epoch=response.epoch)
        self.assertGreater(response.vehicle_id, 0)
        self.assertTrue(response.epoch)
        self.seq = 0

    def _event(self, command, kind, **fields):
        self.seq += 1
        msg = VehicleEvent(
            **self.identity,
            event_key=f'e{self.seq}',
            seq=self.seq,
            type=kind,
            dispatch_id=command.dispatch_id,
            command_id=command.command_id,
            occurred_at=STAMP,
            stop_reason='NONE',
            **fields,
        )
        report = event_report(_wire(msg), now=NOW + AGE, max_age=AGE)
        self.assertEqual(self.fms.reports.on_event(report), ResultCode.APPLIED)

    def _complete(self, command):
        answer = CommandResult(
            **self.identity,
            command_id=command.command_id,
            seq=command.command_id,
            result='COMPLETED',
            stamp=STAMP,
            applied_revision_no=-1,
        )
        report = result_report(_wire(answer), now=NOW + AGE, max_age=AGE)
        self.assertEqual(self.fms.reports.on_command_result(report), ResultCode.APPLIED)

    def _leg(self, source, driving, stop, wait):
        move = self.out.commands[-1]
        self.assertIsInstance(move, VehicleCommand)
        self.assertEqual((move.type, move.target_place_key), ('MOVE_TO', stop))
        self.assertEqual(move.valid_until.sec, STAMP.sec + 30)
        self._event(move, 'STATE_CHANGED', state_from=source, state_to=driving)
        self._event(move, 'DEPARTED')
        self._complete(move)  # Independent result topic can win the race.
        self._event(move, 'ARRIVED', place_key=stop)
        waiting = self.out.commands[-1]
        self.assertEqual((waiting.type, waiting.wait_mode), ('ENTER_WAIT', wait))
        self._event(waiting, 'STATE_CHANGED', state_from=driving, state_to=wait)
        self._complete(waiting)

    def test_one_way_ride(self):
        (x, y), _ = self.graph.places['S3']
        status = VehicleStatus(
            **self.identity,
            seq=1,
            state='IDLE',
            stop_reason='NONE',
            battery_pct=87.5,
            observed_at=STAMP,
            x_m=x,
            y_m=y,
        )
        report = status_report(_wire(status), now=NOW + AGE, max_age=AGE)
        self.assertAlmostEqual(report.battery_v, 7.5)
        self.assertEqual(self.fms.reports.on_status(report), ResultCode.APPLIED)
        request = self.fms.rides.request_ride(1, 'trip', 'S1', 'S2')
        self._leg('IDLE', 'TO_PICKUP', 'S1', 'WAIT_BOARDING')
        for kind in (CheckKind.BOARDING, CheckKind.ALIGHTING):
            self.fms.perception.on_passenger_check(
                request.id, status.vehicle_id, kind, CheckResult.CONFIRMED, str(kind)
            )
            if kind == CheckKind.BOARDING:
                self._leg('WAIT_BOARDING', 'TO_DEST', 'S2', 'STOPPED_WAIT')
        self.assertEqual(request.status, RequestStatus.COMPLETED)
        home = self.out.commands[-1]
        self.assertEqual(home.target_kind, 'DEPOT')
        self._event(
            home, 'STATE_CHANGED', state_from='STOPPED_WAIT', state_to='TO_DEPOT'
        )
        self._event(home, 'DEPARTED')
        self._event(home, 'ARRIVED', place_key='DEPOT')
        self._complete(home)
        body = json.dumps(MemoryOperations(self.fms.store)()).encode()
        code, document = decode_response(response_frame(200, body, 'application/json'))
        self.assertEqual(code, 200)
        snapshot = parse(document, received_at=NOW)
        self.assertEqual(snapshot.requests[0].id, request.id)
        self.assertEqual(snapshot.requests[0].status, 'COMPLETED')
        self.assertEqual(snapshot.vehicles[0].status, 'TO_DEPOT')
        self.assertEqual(snapshot.commands[0].status, 'COMPLETED')
        self.assertEqual(
            self.fms.store.events[-1].details['sourceNs'], STAMP.sec * 10**9 + 123
        )

    def test_unknown_registration_and_unrelated_status(self) -> None:
        unknown = RegisterVehicle.Request(vehicle_no='unknown', state='IDLE')
        reply = register_vehicle(unknown, self.fms.links)
        self.assertEqual((reply.vehicle_id, reply.epoch), (0, ''))
        msg = VehicleStatus(
            **self.identity,
            state='IDLE',
            dispatch_id=77,
            seq=1,
            observed_at=STAMP,
            battery_pct=80.0,
        )
        sample = status_report(msg, now=NOW + AGE, max_age=AGE)
        self.assertEqual(self.fms.reports.on_status(sample), ResultCode.OTHER_DISPATCH)
        vehicle = self.fms.store.vehicles[msg.vehicle_id]
        self.assertIsNone(vehicle.battery.percent)
        self.assertEqual(vehicle.last_seq, {})

    def test_reject_invalid_and_stale_samples(self):
        for fields in (
            {'battery_pct': 101.0},
            {'x_m': float('nan')},
            {'seq': 0},
            {'epoch': ''},
            {'state': 'UNKNOWN'},
            {'observed_at': Time()},
        ):
            values = dict(
                self.identity,
                seq=1,
                state='IDLE',
                stop_reason='NONE',
                battery_pct=80.0,
                observed_at=STAMP,
            )
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                status_report(
                    _wire(VehicleStatus(**(values | fields))),
                    now=NOW + AGE,
                    max_age=AGE,
                )
        status = VehicleStatus(
            **self.identity,
            seq=1,
            state='IDLE',
            stop_reason='NONE',
            battery_pct=80.0,
            observed_at=STAMP,
        )
        for now in (NOW, NOW + 2 * AGE):
            with self.assertRaises(ValueError):
                status_report(status, now=now, max_age=AGE)
