"""Gyro bias removal and decimation for the EKF. Free of ROS.

The BNO055 reports a small turn rate even at rest (about 0.2-0.4 deg/s), which
the EKF would integrate into heading drift. Whenever the wheels say the robot
has been still for settle_s, the resting gyro rate is learned (slow average)
and subtracted from every sample. Samples are averaged in groups of `every`
to lighten the EKF load.
"""

from dataclasses import dataclass


@dataclass
class BiasConfig:
    still_speed: float = 0.005  # m/s, wheel speed counted as standing still.
    still_turn: float = 0.02  # rad/s, wheel turn rate counted as standing still.
    settle_s: float = 1.0  # Still this long before learning.
    alpha: float = 0.02  # Bias learning weight per sample.
    every: int = 3  # Average this many samples into one output.


class BiasRemover:
    def __init__(self, cfg: BiasConfig) -> None:
        self.cfg = cfg
        self.bias = [0.0, 0.0, 0.0]
        self.learned = 0
        self.still_since: float | None = None
        self.acc = [0.0, 0.0, 0.0]
        self.n = 0

    def wheels(self, t: float, speed: float, turn: float) -> None:
        still = abs(speed) < self.cfg.still_speed and abs(turn) < self.cfg.still_turn
        if not still:
            self.still_since = None
        elif self.still_since is None:
            self.still_since = t

    def still(self, t: float) -> bool:
        return self.still_since is not None and t - self.still_since >= self.cfg.settle_s

    def gyro(self, t: float, w: tuple[float, float, float]):
        """Feed one sample; return the averaged, bias-free rate every `every`."""
        if self.still(t):
            a = self.cfg.alpha if self.learned > 50 else 1.0 / (self.learned + 1)
            self.bias = [b + a * (x - b) for b, x in zip(self.bias, w, strict=True)]
            self.learned += 1
        self.acc = [s + x - b for s, x, b in zip(self.acc, w, self.bias, strict=True)]
        self.n += 1
        if self.n < self.cfg.every:
            return None
        out = tuple(s / self.n for s in self.acc)
        self.acc, self.n = [0.0, 0.0, 0.0], 0
        return out
