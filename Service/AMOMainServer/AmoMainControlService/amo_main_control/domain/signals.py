"""SignalKit text grammar and timing limits from the f73221a firmware."""

from dataclasses import dataclass

TARGETS = {'NORTH_GREEN', 'EAST_GREEN', 'ALL_RED'}


def check_plan(times: list[int]) -> None:
    """Validate six board durations in milliseconds. Raise ValueError on mismatch."""
    if len(times) != 6 or any(type(v) is not int for v in times):
        raise ValueError('Expected six integer durations')
    north, east, yellow, red, east_yellow, partner = times
    if not (
        3000 <= north <= 120000
        and 3000 <= east <= 120000
        and 2000 <= yellow <= 10000
        and 1000 <= red <= 10000
        and 2000 <= east_yellow <= 10000
        and (partner == 0 or 5000 <= partner <= 130000)
    ):
        raise ValueError('Invalid signal timings')


def check_command(text: str) -> None:
    """Require the same ASCII command words and timing ranges as the controller."""
    if text == 'AUTO' or text in {f'HOLD {target}' for target in TARGETS}:
        return
    verb, *values = text.split(' ')
    if (
        len(text) > 47
        or verb != 'PLAN'
        or len(values) not in {4, 6}
        or any(not (s.isascii() and s.isdecimal()) for s in values)
    ):
        raise ValueError('Invalid signal command')
    durations = list(map(int, values))
    if len(durations) == 4:
        durations.extend([durations[2], 0])
    check_plan(durations)


@dataclass
class Pending:
    """At most five transmissions, using caller-supplied monotonic seconds."""

    id: int
    command: str
    start: float
    attempts: int = 1

    def poll(self, now: float) -> str:
        """Return SEND, WAIT or TIMEOUT. A late timer never extends the deadline."""
        if now - self.start >= 10:
            return 'TIMEOUT'
        if self.attempts < 5 and now - self.start >= self.attempts * 2:
            self.attempts += 1
            return 'SEND'
        return 'WAIT'
