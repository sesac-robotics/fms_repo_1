"""IF-10 reservation, occupancy and charger evidence in UTC."""

from dataclasses import dataclass
from datetime import datetime

_NEXT = {
    ('RESERVED', 'OCCUPIED'): 'OCCUPIED',
    ('OCCUPIED', 'CHARGE_STARTED'): 'CHARGING',
    ('CHARGING', 'CHARGE_ENDED'): 'ENDED',
    ('CHARGING', 'CHARGE_ERROR'): 'FAULT',
    ('OCCUPIED', 'CHARGE_ERROR'): 'FAULT',
    ('FAULT', 'CHARGE_ENDED'): 'ENDED',
    ('ENDED', 'RELEASED'): 'RELEASED',
    ('OCCUPIED', 'RELEASED'): 'RELEASED',
}


@dataclass
class Allocation:
    """One bay use. A charger stop never releases the bay."""

    id: int
    vehicle_id: int
    place: str
    purpose: str
    allocated: datetime
    status: str = 'RESERVED'
    entered: datetime | None = None
    released: datetime | None = None
    last: datetime | None = None

    def observe(self, kind: str, at: datetime) -> None:
        """Apply a newer sensor event. Invalid transitions leave the record intact."""
        target = _NEXT.get((self.status, kind))
        if (
            not target
            or at <= (self.last or self.allocated)
            or (kind.startswith('CHARGE_') and self.purpose != 'CHARGE')
        ):
            raise ValueError('Out of order or unexpected bay event')
        self.last, self.status = at, target
        if kind == 'OCCUPIED':
            self.entered = at
        if kind == 'RELEASED':
            self.released = at
