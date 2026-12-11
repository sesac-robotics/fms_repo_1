"""IF-10. Only a matching slot sensor may change occupancy."""

from datetime import datetime, timedelta

from amo_main_control.application.context import FmsContext
from amo_main_control.application.dispatch_service import DispatchService
from amo_main_control.domain.enums import VehicleState
from amo_main_control.domain.facility import Allocation


class Depot:
    def __init__(self, ctx: FmsContext, dispatch: DispatchService):
        self.ctx, self.dispatch = ctx, dispatch

    def reserve(self, vehicle_id: int, place: str, purpose: str) -> Allocation:
        """Allocate a known bay for a returning car. Publish only after commit."""
        with self.ctx.store.transaction() as store:
            car = store.vehicles.get(vehicle_id)
            if (
                car is None
                or car.state != VehicleState.TO_DEPOT
                or not car.connected
                or car.awaiting_restart
                or store.open_dispatch_of_vehicle(vehicle_id)
                or purpose not in ('PARK', 'CHARGE')
                or (place, purpose) not in self.ctx.settings.bays
                or not place.strip()
                or any(
                    a.released is None
                    and (a.place == place or a.vehicle_id == vehicle_id)
                    for a in store.allocations.values()
                )
            ):
                raise ValueError('Unavailable vehicle or bay')
            allocation = Allocation(
                store.next_id(), vehicle_id, place, purpose, self.ctx.now()
            )
            store.allocations[allocation.id] = allocation
            return allocation

    def observe(
        self, vehicle_id: int, place: str, key: str, kind: str, at: datetime
    ) -> bool:
        """Apply a fresh UTC event or return False for an identical replay."""
        if at.utcoffset() is None:
            raise ValueError('Expected an aware slot timestamp')
        with self.ctx.store.transaction() as store:
            marker = 'slot-' + key
            evidence = dict(
                place=place, vehicle=vehicle_id, kind=kind, at=at.isoformat()
            )
            previous = store.event_details(marker)
            if previous is not None:
                if previous != evidence:
                    raise ValueError('Slot event key reused')
                return False
            use = store.current_use(vehicle_id)
            if (
                not key.strip()
                or use is None
                or use.place != place
                or not timedelta(0) <= self.ctx.now() - at <= timedelta(seconds=5)
            ):
                raise ValueError('Stale or unrelated bay event')
            use.observe(kind, at)
            self.ctx.event(
                'SLOT_' + kind, marker, vehicle_id=vehicle_id, details=evidence
            )
        if kind == 'RELEASED':
            self.dispatch.try_dispatch()
        return True
