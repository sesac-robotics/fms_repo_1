"""Supported target places and wait modes on the IF-04 wire."""

from amo_main_control.application.messages import VehicleCommand
from amo_main_control.domain.enums import CommandType, TargetKind


def validate_target(command: VehicleCommand) -> None:
    """Reject unsupported commands, cargo locations and unassigned service goals."""
    if command.type is CommandType.MOVE_TO:
        kind = TargetKind(command.target_kind)
        if not command.target_place_key.strip():
            raise ValueError('Missing target place')
        if kind == TargetKind.CARGO_DEPOT and command.target_place_key not in (
            'CARGO_LOAD',
            'CARGO_UNLOAD',
        ):
            raise ValueError('Unknown cargo stop')
        if command.target_kind != TargetKind.DEPOT and command.dispatch_id == 0:
            raise ValueError('Missing dispatch')
    elif command.type is CommandType.ENTER_WAIT:
        waits = {
            'WAIT_BOARDING',
            'STOPPED_WAIT',
            'RETURN_WAIT',
            'COUPLE_WAIT',
            'DECOUPLE_WAIT',
        }
        if command.wait_mode not in waits or command.dispatch_id == 0:
            raise ValueError('Expected a wait mode and dispatch')
    elif command.type not in (CommandType.STOP, CommandType.RESUME):
        raise ValueError('Unsupported vehicle command')
