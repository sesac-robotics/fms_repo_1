"""IF-04/05 correlation and reordering with real service transactions."""

from dataclasses import replace

import pytest

from amo_main_control.application.messages import (
    CommandResultReport,
    VehicleEventReport,
)
from amo_main_control.domain.enums import (
    CommandResult,
    CommandStatus,
    CommandType,
    ResultCode,
    VehicleEventType,
    VehicleState,
)


def _pickup(world):
    fms, link, _, car, _ = world
    fms.rides.request_ride(1, 'pickup', 'S1', 'S2')
    link.pump()
    return fms, link, car, car.drive


def _arrival(car, move):
    return VehicleEventReport(
        'pickup-arrival',
        car.vehicle_id,
        move.dispatch_id,
        move.command_id,
        car.epoch,
        next(car.event_seq),
        VehicleEventType.ARRIVED,
        place_key='S1',
    )


def _result(car, move, result):
    return CommandResultReport(
        move.command_id, car.vehicle_id, car.epoch, next(car.result_seq), result
    )


@pytest.mark.parametrize('kind', [VehicleEventType.ARRIVED, VehicleEventType.DEPARTED])
def test_no_anonymous_movement(world, kind) -> None:
    fms, link, car, move = _pickup(world)
    event = replace(_arrival(car, move), command_id=0, type=kind)
    assert fms.reports.on_event(event) is ResultCode.UNKNOWN_COMMAND
    assert link.sent == [move]
    assert fms.store.events[-1].result_code is ResultCode.UNKNOWN_COMMAND


def test_wrong_target_and_non_movement_command_cannot_start_wait(world) -> None:
    fms, link, car, move = _pickup(world)
    wrong = replace(_arrival(car, move), place_key='S2')
    assert fms.reports.on_event(wrong) is ResultCode.INVALID_TRANSITION
    with fms.store.transaction() as store:
        stop = fms.ctx.issue(store.vehicles[car.vehicle_id], 0, CommandType.STOP)
    fms.ctx.flush()
    event = replace(_arrival(car, move), event_key='wrong', command_id=stop.id)
    assert fms.reports.on_event(event) is ResultCode.UNKNOWN_COMMAND
    assert [c.type for c in link.sent] == [CommandType.MOVE_TO, CommandType.STOP]


def test_completion_before_arrival_and_repeated_arrival(world) -> None:
    fms, link, car, move = _pickup(world)
    complete = _result(car, move, CommandResult.COMPLETED)
    assert fms.reports.on_command_result(complete) is ResultCode.APPLIED
    assert link.sent == [move]
    assert fms.reports.on_event(_arrival(car, move)) is ResultCode.APPLIED
    replay = replace(_arrival(car, move), event_key='same-arrival-new-key')
    assert fms.reports.on_event(replay) is not ResultCode.APPLIED
    assert [c.type for c in link.sent] == [CommandType.MOVE_TO, CommandType.ENTER_WAIT]
    link.pump()
    assert fms.store.vehicles[car.vehicle_id].state is VehicleState.WAIT_BOARDING


@pytest.mark.parametrize('late', list(CommandResult))
def test_completed_command_is_immutable(world, late) -> None:
    fms, link, car, move = _pickup(world)
    link.arrive(car.vehicle_id)
    link.pump()
    command = fms.store.commands[move.command_id]
    before = replace(command)
    assert command.status is CommandStatus.COMPLETED
    reply = _result(car, move, late)
    assert fms.reports.on_command_result(reply) is ResultCode.INVALID_TRANSITION
    assert command == before
    assert not fms.store.vehicles[car.vehicle_id].awaiting_restart
    assert fms.store.events[-1].result_code is ResultCode.INVALID_TRANSITION


def test_new_epoch_cannot_revive_expired_command(world) -> None:
    fms, link, car, move = _pickup(world)
    fresh = link.connect(car.vehicle_no, 'S3')
    reply = _result(fresh, move, CommandResult.ACCEPTED)
    assert fms.reports.on_command_result(reply) is ResultCode.STALE_EPOCH
    assert fms.store.commands[move.command_id].status is CommandStatus.EXPIRED
    assert fms.store.vehicles[car.vehicle_id].awaiting_restart


@pytest.mark.parametrize('failure', [CommandResult.FAILED, CommandResult.REJECTED])
def test_failed_or_rejected_command_cannot_be_reopened(world, failure) -> None:
    fms, _, car, move = _pickup(world)
    assert (
        fms.reports.on_command_result(_result(car, move, failure)) is ResultCode.APPLIED
    )
    command = fms.store.commands[move.command_id]
    before = replace(command)
    assert command.status == CommandStatus(failure)
    late = _result(car, move, CommandResult.ACCEPTED)
    assert fms.reports.on_command_result(late) is ResultCode.INVALID_TRANSITION
    assert command == before
    assert fms.store.vehicles[car.vehicle_id].awaiting_restart


def test_wrong_vehicle_cannot_settle_or_revive_a_silent_link(world) -> None:
    fms, _, car, move = _pickup(world)
    other = world[-1]
    world[2].advance(11)
    fms.links.check_links()
    reply = _result(other, move, CommandResult.COMPLETED)
    assert fms.reports.on_command_result(reply) is ResultCode.UNKNOWN_COMMAND
    assert not fms.store.vehicles[other.vehicle_id].connected
    assert fms.store.commands[move.command_id].vehicle_id == car.vehicle_id
