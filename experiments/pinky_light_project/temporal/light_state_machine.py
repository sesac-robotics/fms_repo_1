"""Timestamp-based state persistence; never convert missing tails into light_off."""

from dataclasses import dataclass

STATES = {'red_light', 'light_off', 'left_yellow', 'right_yellow'}


@dataclass
class LightStateMachine:
    confirm_s: float = 0.10
    expiry_s: float = 0.60
    blink_hold_s: float = 0.65
    allow_blink_hold: bool = False
    state: str = 'unknown'
    pending: str = 'unknown'
    pending_since: float = 0.0
    last_seen: float = -1e9
    last_turn_seen: float = -1e9
    last_timestamp: float = -1e9

    def update(self, timestamp, observed='unknown', confidence=0.0, visible=False):
        if timestamp < self.last_timestamp:
            self.state = 'unknown'
            self.pending = 'unknown'
            self.last_seen = -1e9
        self.last_timestamp = timestamp
        valid = visible and observed in STATES and confidence >= 0.45
        if valid:
            self.last_seen = timestamp
            if observed in {'left_yellow', 'right_yellow'}:
                self.last_turn_seen = timestamp
            hold = (
                self.allow_blink_hold
                and observed == 'light_off'
                and self.state in {'left_yellow', 'right_yellow'}
                and timestamp - self.last_turn_seen <= self.blink_hold_s
            )
            if not hold:
                if self.pending != observed:
                    self.pending = observed
                    self.pending_since = timestamp
                if timestamp - self.pending_since >= self.confirm_s:
                    self.state = observed
        else:
            self.pending = 'unknown'
        if timestamp - self.last_seen > self.expiry_s:
            self.state = 'unknown'
        return self.state
