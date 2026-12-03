"""Present a vehicle's reported values without deriving dispatch authority."""

from datetime import UTC, datetime

from .i18n import Text, display_time
from .models import Vehicle
from .vision_readings import VisionReading, vehicle_vision_summary


def received_vehicle_status(vehicle: Vehicle | None, tr: Text) -> str:
    """Display missing vehicle status explicitly, with normal status localization."""
    if vehicle is None or vehicle.status.upper() in {'', 'UNKNOWN'}:
        return tr('not_received')
    return tr.status(vehicle.status)


def vehicle_details(
    vehicle: Vehicle,
    vision: tuple[VisionReading, ...],
    tr: Text,
    *,
    now: datetime | None = None,
) -> dict[str, str]:
    """Format SI telemetry and Seoul receipt time using an optional aware clock value."""
    unknown = tr('unknown')
    setting = vehicle.dispatch_enabled
    battery = vehicle.battery_percent
    position = vehicle.position_m
    return {
        'vehicle_no': vehicle.number,
        'status': received_vehicle_status(vehicle, tr),
        'battery': f'{battery:g}%' if battery is not None else tr('not_received'),
        'connection': tr.status(vehicle.connection),
        'stop_reason': tr.status(vehicle.stop_reason),
        'vision_reading': vehicle_vision_summary(vision, vehicle.number, tr),
        'dispatch_setting': (
            tr('dispatch_allowed' if setting else 'dispatch_blocked')
            if setting is not None
            else unknown
        ),
        # The snapshot carries no authoritative route-specific assessment.
        'dispatch_eligibility': unknown,
        'observation_received_at': _observation_received(vehicle, tr, now),
        'position': (
            f'{position[0]:.3f}, {position[1]:.3f} m'
            if position is not None
            else unknown
        ),
        'reported_yaw': (
            f'{vehicle.yaw_rad:.3f} rad' if vehicle.yaw_rad is not None else unknown
        ),
        'reported_speed': (
            f'{vehicle.speed_mps:.3f} m/s' if vehicle.speed_mps is not None else unknown
        ),
    }


def _observation_received(vehicle: Vehicle, tr: Text, now: datetime | None) -> str:
    if vehicle.sample is None:
        return tr('unknown')
    raw = vehicle.sample[2]
    time = display_time(raw)
    if vehicle.connection.upper() not in {'DISCONNECTED', 'OFFLINE', 'LOST'}:
        return time
    try:
        received = datetime.fromisoformat(raw)
    except ValueError:
        return time
    if received.tzinfo is None:
        return time
    seconds = (
        (now if now is not None else datetime.now(UTC)) - received
    ).total_seconds()
    if seconds < 0:
        return time
    return tr('last_observation_age', time=time, seconds=int(seconds))
