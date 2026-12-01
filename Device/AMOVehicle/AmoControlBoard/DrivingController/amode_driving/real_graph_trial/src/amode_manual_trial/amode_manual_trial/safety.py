"""Fail-closed velocity permission independent of ROS and wall-clock changes."""

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Velocity:
    """The two supported differential-drive command components."""

    linear_x: float = 0.0
    angular_z: float = 0.0


@dataclass(frozen=True, slots=True)
class GuardDecision:
    command: Velocity
    allowed: bool
    reason: str


def supported_velocity(
    components: tuple[float, float, float, float, float, float],
) -> Velocity | None:
    """Reject non-planar or malformed Twist components instead of dropping them."""
    if not all(math.isfinite(v) for v in components):
        return None
    if any(components[i] != 0.0 for i in (1, 2, 3, 4)):
        return None
    return Velocity(components[0], components[5])


class GuardCore:
    """Require fresh permission, sensors, commands and exclusive motor output."""

    def __init__(
        self,
        *,
        motion_enabled: bool = False,
        max_linear: float = 0.05,
        max_angular: float = 0.6,
        heartbeat_timeout: float = 0.3,
        scan_timeout: float = 0.5,
        odom_timeout: float = 0.3,
        command_timeout: float = 0.3,
    ) -> None:
        values = (
            max_linear,
            max_angular,
            heartbeat_timeout,
            scan_timeout,
            odom_timeout,
            command_timeout,
        )
        ceilings = (0.05, 0.6, 0.3, 0.5, 0.3, 0.3)
        if any(
            not math.isfinite(v) or not 0 < v <= c
            for v, c in zip(values, ceilings, strict=True)
        ):
            raise ValueError('Guard limits must be positive and within trial bounds')
        self.motion_enabled = motion_enabled
        self.max_linear, self.max_angular = max_linear, max_angular
        self._timeouts = dict(
            zip(('heartbeat', 'scan', 'odom', 'command'), values[2:], strict=True)
        )
        self._received: dict[str, float | None] = dict.fromkeys(self._timeouts)
        self._valid = dict.fromkeys(self._timeouts, False)
        self._exclusive = False
        self._velocity = Velocity()

    def _update(self, name: str, valid: bool, now: float) -> None:
        self._received[name] = now if math.isfinite(now) else None
        self._valid[name] = valid and math.isfinite(now)

    def heartbeat(self, allowed: bool, now: float) -> None:
        self._update('heartbeat', allowed is True, now)

    def scan(self, valid: bool, now: float) -> None:
        self._update('scan', valid, now)

    def odom(self, valid: bool, now: float) -> None:
        self._update('odom', valid, now)

    def publishers(self, sole_output_publisher: bool) -> None:
        self._exclusive = sole_output_publisher

    def command(self, velocity: Velocity | None, now: float) -> None:
        valid = velocity is not None and all(
            math.isfinite(v) for v in (velocity.linear_x, velocity.angular_z)
        )
        if valid and velocity is not None:
            valid = (
                0 <= velocity.linear_x <= 2 * self.max_linear
                and abs(velocity.angular_z) <= 2 * self.max_angular
            )
        self._update('command', valid, now)
        self._velocity = (
            Velocity()
            if not valid or velocity is None
            else Velocity(
                min(velocity.linear_x, self.max_linear),
                max(-self.max_angular, min(velocity.angular_z, self.max_angular)),
            )
        )

    def evaluate(self, now: float) -> GuardDecision:
        reason = ''
        if not self.motion_enabled:
            reason = 'motion_disabled'
        elif not math.isfinite(now):
            reason = 'invalid_clock'
        elif not self._exclusive:
            reason = 'output_publisher_conflict'
        else:
            for name, timeout in self._timeouts.items():
                received = self._received[name]
                if received is None or not 0 <= now - received <= timeout:
                    reason = f'{name}_stale'
                    break
                if not self._valid[name]:
                    reason = (
                        f'{name}_not_allowed'
                        if name == 'heartbeat'
                        else (f'{name}_invalid')
                    )
                    break
        return GuardDecision(
            Velocity() if reason else self._velocity, not reason, reason or 'ready'
        )
