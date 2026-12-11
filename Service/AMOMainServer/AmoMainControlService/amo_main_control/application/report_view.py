"""Read command and assignment facts inside the report transaction."""

from amo_main_control.application import motion
from amo_main_control.application.context import FmsContext
from amo_main_control.application.records import Vehicle
from amo_main_control.domain.enums import CommandType
from amo_main_control.domain.report_check import Drive, Stream, VehicleView


def vehicle_view(
    ctx: FmsContext,
    vehicle: Vehicle | None,
    stream: Stream,
) -> VehicleView | None:
    """Snapshot the registered vehicle and the latest drive in its epoch."""
    if vehicle is None or not vehicle.epoch:
        return None
    store = ctx.store
    dispatch = store.open_dispatch_of_vehicle(vehicle.id)
    command = motion.latest_drive(ctx, vehicle) if stream is Stream.EVENT else None
    drive = None
    if command is not None:
        # A second arrival may use a new event key before ENTER_WAIT is answered.
        # Commands persist across a server restart, unlike the in-memory event list.
        wait_sent = any(
            c.vehicle_id == vehicle.id
            and c.epoch == vehicle.epoch
            and c.id > command.id
            and c.type is CommandType.ENTER_WAIT
            for c in store.commands.values()
        )
        drive = Drive(
            command.id,
            command.dispatch_id,
            command.status,
            command.params.get('target_kind', ''),
            command.params.get('target_place_key', ''),
            wait_sent,
        )
    return VehicleView(
        epoch=vehicle.epoch,
        last_seq=dict(vehicle.last_seq),
        state=vehicle.state,
        open_dispatch_id=dispatch.id if dispatch else 0,
        open_command_ids=(
            store.open_command_ids(vehicle.id, vehicle.epoch)
            if stream is not Stream.STATUS
            else frozenset()
        ),
        drive=drive,
        battery_percent=vehicle.battery.percent,
        bay_reserved=store.current_use(vehicle.id) is not None,
    )
