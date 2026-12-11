"""Lane keeping by vision alone: drive along the lane the camera sees.

No map: any taped or painted road (basic function 1 on a real track), with
the brain's steering and the curvature of the seen lane. The low camera sees
from 0.2 m ahead, so recent sightings are kept in odom to reach the robot.
Stops after `distance` metres. A short dropout is bridged on memory (0.1 m);
a longer one stops the robot until the lane is steady again (on the board the
vision finds a corner again while standing). Tight corners are driven slowly.
Where the vision stack loses a corner, the road's edge line leads instead.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field, replace

from amode_drive import geometry
from amode_drive.brain import Command, Sense
from amode_drive.curves import circle, curve_cap, smooth
from amode_drive.follow import Limits, ramp, stop_cap, track
from amode_drive.geometry import Point, Polyline, Pose, apply, apply_all, inverse
from amode_drive.lanechoice import LaneChoice
from amode_drive.linememory import LineMemory


@dataclass(slots=True)
class KeepConfig:
    limits: Limits = field(default_factory=Limits)
    vision_age_s: float = 0.4
    lost_s: float = 4.0  # Lane unseen this long: stop.
    blind_m: float = 0.1  # Or driven this far on the remembered path.
    lost_share: float = 0.6  # Speed share while the lane is unseen.
    memory_s: float = 4.0  # Sightings kept to fill the gap below the camera.
    behind_m: float = 0.15  # Path kept behind the robot.
    stop_at_line: bool = False  # Stop at the first stop line seen, then end.
    line_reach: float = 0.65  # Seen stop lines further than this are ignored.
    line_wait_s: float = 1.0  # Standing at the line before the run ends.
    resume_frames: int = 3  # After a stop, a lane steady over this many frames ...
    resume_jump: float = 0.03  # ... moving less than this between them (m).
    tight_bend: float = 3.0  # 1/m: a tight corner (radius 0.33 m or less) ...
    tight_speed: float = 0.04  # ... is driven this slowly, to keep the lines in view.
    corner_in_m: float = 0.025  # ... aiming this far inside (on the board it ran wide).


class LaneKeeper:
    uses_seen_lane = True  # The ROS node feeds it the seen centreline.

    def __init__(self, distance: float, config: KeepConfig | None = None) -> None:
        self.distance = distance
        self.config = config or KeepConfig()
        self.mission = None  # No map mission; the simulator may set one.
        self.held = False
        self.v = 0.0
        self.t: float | None = None
        self.travelled = 0.0
        self.last: Pose | None = None
        self.seen_t = -math.inf
        self.seen_d = 0.0  # Distance travelled at the newest sighting.
        self.memory: deque[tuple[float, Point]] = deque()
        self.lines = LineMemory()  # Stop lines that stay put on the floor (odom).
        self.bend_seen = 0.0  # Curvature of the lane last followed.
        self.waiting = False  # Stopped for a lost lane; resume on a steady one.
        self.steady, self.prev_y = 0, None
        self.at_line_t: float | None = None
        self.events: list[tuple[float, str]] = []
        self.choice, self.source = LaneChoice(), 'none'

    def start(self, stops, odom: Pose, name: str = 'LK') -> None:
        self.travelled, self.last, self.v = 0.0, odom, 0.0
        self.memory.clear()
        self.at_line_t = None
        self.lines.clear()
        self.bend_seen, self.waiting, self.steady, self.prev_y = 0.0, False, 0, None
        self.choice.reset()
        self.events.append((self.t or 0.0, f'start {name}'))

    def hold(self, on: bool) -> None:
        self.held = on

    def _idle(self, state: str) -> Command:
        self.v = 0.0
        return Command(0.0, 0.0, state, 'vision', [], self.held, {})

    def _remember(self, s: Sense) -> None:
        cfg = self.config
        fresh = s.lane is not None and s.t - s.lane_t <= cfg.vision_age_s
        if fresh and len(s.lane) >= 3 and s.lane_t > self.seen_t:
            self.seen_t, self.seen_d = s.lane_t, self.travelled
            y = apply(inverse(s.odom), s.lane[0])[1]  # Where the new lane starts.
            near = self.prev_y is not None and abs(y - self.prev_y) < cfg.resume_jump
            self.steady, self.prev_y = (self.steady + 1 if near else 1), y
            self.memory.extend((s.lane_t, p) for p in s.lane)
        while self.memory and s.t - self.memory[0][0] > cfg.memory_s:
            self.memory.popleft()

    def _path(self, s: Sense) -> list[Point]:
        """Base frame path: remembered points under and behind the robot,
        then the newest sighting."""
        base_from_odom = inverse(s.odom)
        raw = [apply(base_from_odom, p) for t, p in self.memory if t == self.seen_t]
        if len(raw) < 3:
            return []
        newest = [raw[0], *smooth(raw), raw[-1]]
        first = newest[0][0]
        bins: dict[int, list[Point]] = {}  # 2 cm bins along x, averaged.
        for t, p in self.memory:
            q = apply(base_from_odom, p)
            if t < self.seen_t and -self.config.behind_m <= q[0] < first - 0.01:
                bins.setdefault(math.floor(q[0] / 0.02), []).append(q)
        thin = [
            (sum(q[0] for q in b) / len(b), sum(q[1] for q in b) / len(b))
            for _, b in sorted(bins.items())
        ]
        joined = [*thin, *newest]
        if joined[0][0] > 0.01 - self.config.behind_m:  # Extend straight back.
            (ax, ay), (bx, by) = joined[0], joined[min(3, len(joined) - 1)]
            yaw = math.atan2(by - ay, bx - ax)
            back = ax + self.config.behind_m
            joined.insert(0, (ax - back * math.cos(yaw), ay - back * math.sin(yaw)))
        return joined

    def _line_room(self, s: Sense) -> float | None:
        """Metres from the front bumper (plus the stop gap) to the stop line."""
        cfg, lim = self.config, self.config.limits
        if not cfg.stop_at_line:
            return None
        if s.stop is not None and s.t - s.stop_t <= cfg.vision_age_s:
            ahead = apply(inverse(s.odom), s.stop)[0]
            if 0.0 < ahead <= cfg.line_reach:
                self.lines.add(s.stop, s.odom[:2])
        if self.lines.line is None:
            return None
        ahead = apply(inverse(s.odom), self.lines.line)[0]
        return ahead - lim.half_length - lim.line_gap

    def step(self, s: Sense) -> Command:
        dt = 0.05 if self.t is None else min(max(s.t - self.t, 0.0), 0.2)
        self.t = s.t
        cfg, lim = self.config, self.config.limits
        if self.last is None:
            return self._idle('idle')
        step = math.dist(s.odom[:2], self.last[:2])
        if self.v <= 0.001:  # Standing: odometry drift is not distance driven.
            self.last = s.odom
        elif step >= 0.01:  # Moving: count it, in steps above the jitter.
            self.travelled, self.last = self.travelled + step, s.odom
        left = self.distance - self.travelled
        if left <= 0.005:
            return self._idle('arrived')
        lane, lane_t, self.source = self.choice.pick(
            s.t, s.lane, s.lane_t, s.edge, s.edge_t
        )
        self._remember(replace(s, lane=lane, lane_t=lane_t))
        room = self._line_room(s)
        if room is not None and room <= 0.004 and self.v <= 2 * lim.creep:
            self.at_line_t = self.at_line_t or s.t  # At the line: wait, then end.
            if s.t - self.at_line_t >= cfg.line_wait_s:
                return self._idle('arrived')
            self.v = 0.0
            return Command(0.0, 0.0, 'line', 'vision', [], self.held, {})
        pts = self._path(s)
        lost = s.t - self.seen_t
        blind = self.travelled - self.seen_d  # Driven on memory alone.
        if len(pts) < 3 or lost > cfg.lost_s or blind > cfg.blind_m:
            if not self.waiting:  # Count steady frames from here on.
                self.steady, self.prev_y = 0, None
            self.waiting, self.v = True, 0.0
        if self.waiting and (
            lost > cfg.vision_age_s / 2 or self.steady < cfg.resume_frames
        ):
            return Command(0.0, 0.0, 'no_lane', 'vision', [], self.held, {})
        self.waiting = False
        if abs(self.bend_seen) >= cfg.tight_bend:
            pts = geometry.offset(pts, math.copysign(cfg.corner_in_m, self.bend_seen))
        path = Polyline(pts)
        s0, e = path.project((0.0, 0.0), -0.3, 0.4)
        caps = {
            'cruise': lim.v_max,
            'curve': curve_cap(lim, path, s0, self.v),
            'goal': stop_cap(lim, left),
        }
        if lost > cfg.vision_age_s / 2:
            caps['no_lane'] = lim.v_max * cfg.lost_share
        if abs(self.bend_seen) >= cfg.tight_bend:
            caps['tight'] = cfg.tight_speed
        if self.held:
            caps['hold'] = 0.0
        if room is not None:
            caps['line'] = stop_cap(lim, room)
        state = min(caps, key=caps.get)
        self.v = ramp(lim, self.v, caps[state], dt)
        bend = circle(path, s0 + lim.preview_s * self.v, 0.06)
        v, w = track(lim, path, self.v, bend)
        self.bend_seen += 0.3 * (bend - self.bend_seen)  # A curve, not one frame.
        route = apply_all(s.odom, pts)
        info = {'d': round(self.travelled, 3), 'left': round(left, 3),
                'offset': round(e, 3), 'bend': round(bend, 2), 'src': self.source,
                'caps': {k: round(x, 3) for k, x in caps.items()}}  # fmt: skip
        return Command(v, w, state, 'vision', route, self.held, info)
