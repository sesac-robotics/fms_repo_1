"""The five basic driving functions as runnable scenarios on the F-17 map.

1 lane centre keeping, 2 stop line and right and left turns, 3 signals and
signs, 4 lane change, 5 lane change with vehicles ahead and behind; F6 adds the cargo
unloading yard of the work-in-progress map. Stops are
(lane id, metres along the lane); the first stop is where the robot is placed.
The same definitions drive the simulator and the real robot.
"""

from __future__ import annotations

from dataclasses import dataclass, field

Stop = tuple[str, float]


@dataclass(frozen=True, slots=True)
class Actor:
    name: str
    stops: tuple[Stop, ...]
    speed: float  # 0 for a parked vehicle.


@dataclass(frozen=True, slots=True)
class Scenario:
    key: str
    function: int
    title: str
    stops: tuple[Stop, ...]
    actors: tuple[Actor, ...] = ()
    signals: str = 'sim'  # sim, topic (real controller) or none (stop and go)
    phase_offset: float = 0.0  # Seconds into the simulated signal cycle.
    seconds: float = 200.0
    expect: dict = field(default_factory=dict)
    road: str = ''  # Test road (amode_drive.testroads) instead of the full board.


def _test(key, fn, title, road, stops, **kw) -> Scenario:
    return Scenario(key, fn, title, stops, road=road, seconds=90.0, **kw)


# Runs on the test roads; stops are given on the full board's lanelets.
TEST_RUNS = (
    _test('R1a', 1, 'Outer lane through the 442 mm corner', 'R1',
          (('left_out_b', 0.45), ('top_out_a', 0.4)), signals='none'),
    _test('R1b', 1, 'Inner lane through the 248 mm corner', 'R1',
          (('left_in_b', 0.45), ('top_in_a', 0.4)), signals='none'),
    _test('R2a', 2, 'Stop line, then right turn to the west road', 'R2',
          (('n_sb', 0.05), ('w_wb_b', 0.2)), phase_offset=17.0,
          expect={'turns': ('right',)}),
    _test('R2b', 2, 'Stop line, then left turn to the east road', 'R2',
          (('n_sb', 0.05), ('e_eb', 0.2)), phase_offset=17.0,
          expect={'turns': ('left',)}),
    _test('R3', 3, 'Signal: wait on red, cross on green', 'R3',
          (('w_eb', 0.05), ('e_eb', 0.2)), phase_offset=0.0),
    _test('R4', 3, 'Signs: slow to 30 in the school zone, back to 50', 'R4',
          (('bottom_a', 0.02), ('bottom_d', 0.12)), signals='none',
          expect={'school_max': 0.062}),
    _test('R5a', 4, 'Lane change right', 'R5',
          (('top_out_a', 0.05), ('top_in_b', 0.6)), signals='none',
          expect={'changes': 1}),
    _test('R5b', 4, 'Lane change left', 'R5',
          (('top_in_a', 0.05), ('top_out_b', 0.6)), signals='none',
          expect={'changes': 1}),
    _test('R5c', 5, 'Lane change past a parked car, after a car in the other lane',
          'R5', (('top_out_a', 0.05), ('top_in_b', 0.45)), signals='none',
          actors=(Actor('parked', (('top_out_b', 0.35), ('top_out_b', 0.36)), 0.0),
                  Actor('passing', (('top_in_a', 0.0), ('tr_in', 0.1)), 0.04)),
          expect={'changes': 1}),
)  # fmt: skip

SCENARIOS = {
    s.key: s
    for s in (
        Scenario(
            'F1',
            1,
            'Lane centre keeping: one lap of the outer loop',
            (
                ('left_out_b', 0.1),
                ('top_out_b', 0.3),
                ('right_out_b', 0.3),
                ('left_out_b', 0.05),
            ),  # fmt: skip
            signals='none',
            expect={'school_max': 0.062},
        ),
        Scenario(
            'F2',
            2,
            'Stop line, right turn north to west, then left turn north to east',
            (
                ('top_in_a', 0.05),
                ('x_n_w', 0.2),
                ('top_in_a', 0.3),
                ('x_n_e', 0.3),
                ('e_eb', 0.2),
            ),  # fmt: skip
            phase_offset=17.0,
            expect={'turns': ('right', 'left'), 'gates': 2},
        ),
        Scenario(
            'F3',
            3,
            'School zone signs (30 then 50) and the west signal, straight across',
            (('bottom_a', 0.05), ('e_eb', 0.2)),
            phase_offset=0.0,
            expect={'school_max': 0.062, 'gates': 1},
        ),
        Scenario(
            'F4',
            4,
            'Lane changes: left on the west side, right on the top side',
            (('left_in_b', 0.05), ('left_out_d', 0.35), ('top_in_b', 0.5)),
            signals='none',
            expect={'changes': 2},
        ),
        Scenario(
            'F5',
            5,
            'Overtake a stopped car after a car in the other lane has passed',
            (('top_out_a', 0.05), ('right_out_c', 0.3)),
            actors=(
                Actor('parked', (('top_out_b', 0.35), ('top_out_b', 0.36)), 0.0),
                Actor('passing', (('tl_in', 0.3), ('right_in_b', 0.6)), 0.05),
                Actor('behind', (('tl_out', 0.15), ('top_out_b', 0.0)), 0.06),
            ),
            signals='none',
            expect={'overtakes': 1},
        ),
        *TEST_RUNS,
        Scenario(
            'F6',
            0,
            'Cargo: right outer lane into the unloading yard, stop at the unloader',
            (('right_out_a', 0.1), ('yard_dock', 0.2)),
            signals='none',
        ),
    )
}
