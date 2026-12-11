"""Optional Jazzy check for non-actuating IF-04 service commands and local lifecycle."""

from contextlib import ExitStack
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from rclpy.serialization import deserialize_message, serialize_message
from service_world import CARGO, customer, seed

from amo_main_control.adapters.ros.vehicle_wire import command_message
from amo_main_control.application.messages import VehicleCommand
from amo_main_control.domain.enums import CommandType
from amo_main_control.runtime import build


def test_local_ros_starts_without_inventing_vehicles_or_reports(database):
    settings = seed(database)
    with psycopg.connect(database) as conn:
        conn.execute("INSERT INTO vehicles VALUES (11, 'TEST-01', false, now())")
    with ExitStack() as stack:
        runtime = build(replace(settings, ros_vehicles='TEST-01:87'), stack)
        app = customer(runtime, stack)
        assert (
            app.post('/api/rides', json=CARGO).json()['ride']['status']
            == 'WAITING_DISPATCH'
        )
        assert not runtime.fleet.store.commands
        assert not runtime.fleet.store.vehicles[11].connected


def test_checked_cargo_targets_and_rental_wait_round_trip():
    now = datetime.now(UTC)
    base = VehicleCommand(
        1,
        2,
        3,
        'test',
        CommandType.MOVE_TO,
        target_kind='CARGO_DEPOT',
        valid_until=now + timedelta(seconds=10),
    )
    for key in ('CARGO_LOAD', 'CARGO_UNLOAD'):
        msg = command_message(replace(base, target_place_key=key), now=now)
        got = deserialize_message(serialize_message(msg), type(msg))
        assert got.target_kind == 'CARGO_DEPOT' and got.target_place_key == key
    for mode in ('COUPLE_WAIT', 'DECOUPLE_WAIT', 'RETURN_WAIT'):
        cmd = replace(base, type=CommandType.ENTER_WAIT, target_kind='', wait_mode=mode)
        msg = command_message(cmd, now=now)
        assert deserialize_message(serialize_message(msg), type(msg)).wait_mode == mode
    for invalid in (
        replace(base, target_place_key='S2'),
        replace(base, dispatch_id=0, target_place_key='CARGO_LOAD'),
        replace(base, type=CommandType.ENTER_WAIT, wait_mode='BAD'),
    ):
        with pytest.raises(ValueError):
            command_message(invalid, now=now)
