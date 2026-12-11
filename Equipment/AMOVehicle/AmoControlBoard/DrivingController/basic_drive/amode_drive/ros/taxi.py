"""Translate the IF-04 taxi profile to existing mission JSON and back.

One session per registration. Arrival requires a fresh correlated stopped pose
in the shared map. Legacy velocity commands alone cannot establish arrival.
"""

import json
import math
from dataclasses import dataclass

from amo_msgs.msg import VehicleCommand, VehicleEvent
from amode_map.graph import RoadGraph
from builtin_interfaces.msg import Time

from amode_drive.commands import parse

_TRAVEL = {'PICKUP': 'TO_PICKUP', 'DEST': 'TO_DEST', 'DEPOT': 'TO_DEPOT'}
_START = {
    'PICKUP': {'IDLE', 'TO_DEPOT'},
    'DEST': {'WAIT_BOARDING'},
    'DEPOT': {'STOPPED_WAIT', 'WAIT_BOARDING', 'TO_PICKUP'},
}
_WAIT = {'TO_PICKUP': 'WAIT_BOARDING', 'TO_DEST': 'STOPPED_WAIT'}


@dataclass
class Taxi:
    """A simulation session. The caller owns the ROS node and JSON transport."""

    graph: RoadGraph
    vehicle: int
    epoch: str
    place: str
    state: str = 'IDLE'
    last_id: int = 0
    sequence: int = 0
    active: VehicleCommand | None = None
    arrived: bool = False
    last_sample_ns: int = 0

    def accept(self, command: VehicleCommand, now_ns: int) -> str | None:
        """Return parsed mission JSON or None for a wait. Reject replay or expiry."""
        c = command
        until = c.valid_until
        if (
            c.vehicle_id != self.vehicle
            or not self.epoch
            or c.epoch != self.epoch
            or c.command_id <= self.last_id
            or until.nanosec >= 10**9
            or not 0 < now_ns < until.sec * 10**9 + until.nanosec
            or c.revision_no
            or c.route_revision_id
            or c.intersection_key
            or c.drive_profile
        ):
            raise ValueError('Invalid session, deadline or unsupported profile')
        mission = None
        if c.type == 'MOVE_TO':
            if (
                self.state not in _START.get(c.target_kind, ())
                or c.target_place_key not in self.graph.places
                or (
                    c.target_kind == 'DEPOT'
                    and (c.target_place_key != 'DEPOT' or c.dispatch_id != 0)
                )
                or (
                    c.target_kind != 'DEPOT'
                    and (
                        c.dispatch_id <= 0
                        or c.target_place_key not in {'S1', 'S2', 'S3', 'S4'}
                    )
                )
                or (
                    c.target_kind == 'DEST'
                    and (not self.active or self.active.dispatch_id != c.dispatch_id)
                )
            ):
                raise ValueError('Unexpected route')
            mission = json.dumps(
                dict(
                    cmd='start',
                    name=f'{self.epoch}-{c.command_id}',
                    stops=[
                        self.graph.access(self.place),
                        self.graph.access(c.target_place_key),
                    ],
                    mapId=self.graph.map_id,
                    mapVersion=self.graph.version,
                )
            )
            parse(mission, frozenset(self.graph.lanes))
        elif (
            c.type != 'ENTER_WAIT'
            or not self.arrived
            or not self.active
            or self.active.dispatch_id != c.dispatch_id
            or _WAIT.get(self.state) != c.wait_mode
        ):
            raise ValueError('Unexpected wait or unsupported command')
        self.last_id, self.active, self.arrived = c.command_id, c, False
        self.last_sample_ns = now_ns - 1
        return mission

    def _event(self, stamp: Time, kind: str, **fields) -> VehicleEvent:
        c = self.active
        self.sequence += 1
        return VehicleEvent(
            vehicle_id=self.vehicle,
            epoch=self.epoch,
            seq=self.sequence,
            dispatch_id=c.dispatch_id,
            command_id=c.command_id,
            type=kind,
            event_key=f'{c.command_id}-{kind}',
            occurred_at=stamp,
            **fields,
        )

    def waiting(self, stamp: Time) -> VehicleEvent:
        """Report an applied wait only after the preceding arrival was verified."""
        c = self.active
        if not c or c.type != 'ENTER_WAIT' or self.state == c.wait_mode:
            raise ValueError('No pending wait')
        previous, self.state = self.state, c.wait_mode
        return self._event(
            stamp, 'STATE_CHANGED', state_from=previous, state_to=self.state
        )

    def observe(self, raw: str, now_ns: int) -> list[VehicleEvent]:
        """Translate sampled map pose and measured speed. Times are UTC Unix ns."""
        c = self.active
        doc = json.loads(raw)
        if (
            not c
            or c.type != 'MOVE_TO'
            or self.arrived
            or not isinstance(doc, dict)
            or doc.get('mission') != f'{self.epoch}-{c.command_id}'
            or doc.get('mapVersion') != self.graph.version
            or doc.get('mapId') != self.graph.map_id
            or doc.get('odom_stale') is not False
        ):
            raise ValueError('Uncorrelated or stale sample')
        t = doc.get('observedNs')
        if (
            type(t) is not int
            or not self.last_sample_ns < t <= now_ns
            or now_ns - t > 10**9
        ):
            raise ValueError('Invalid sample time')
        stamp = Time(sec=t // 10**9, nanosec=t % 10**9)
        data = [doc.get(k) for k in ('xM', 'yM', 'speedMps')]
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in data):
            raise ValueError('Expected finite position and measured speed')
        x, y, v = data
        state = _TRAVEL[c.target_kind]
        if self.state != state:
            if doc.get('state') != 'drive' or v <= 0.002:
                raise ValueError('No observed departure')
            self.last_sample_ns = t
            previous, self.state = self.state, state
            return [
                self._event(
                    stamp, 'STATE_CHANGED', state_from=previous, state_to=state
                ),
                self._event(stamp, 'DEPARTED'),
            ]
        if doc.get('state') != 'arrived':
            self.last_sample_ns = t
            return []
        lane, s = self.graph.access(c.target_place_key)
        if abs(v) > 0.002 or math.dist((x, y), self.graph.lanes[lane].at(s)[:2]) > 0.05:
            raise ValueError('Arrival requires a stopped pose at the lane access point')
        self.place, self.arrived = c.target_place_key, True
        return [self._event(stamp, 'ARRIVED', place_key=self.place)]
