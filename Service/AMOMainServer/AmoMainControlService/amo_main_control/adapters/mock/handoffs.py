"""Synthetic customer and cargo observations at F-17 stops, without physical I/O."""

import logging

from amo_main_control.adapters.mock.car import MockCar
from amo_main_control.application.cargo_service import CargoObservation, confirm
from amo_main_control.application.fms import Fms
from amo_main_control.application.ride_service import RideError
from amo_main_control.domain.enums import CheckKind, CheckResult
from amo_main_control.domain.enums import VehicleState as S

_log = logging.getLogger(__name__)
_PASSENGER = {
    S.WAIT_BOARDING: CheckKind.BOARDING,
    S.STOPPED_WAIT: CheckKind.ALIGHTING,
    S.RETURN_WAIT: CheckKind.ALIGHTING,
}


def at_stop(fms: Fms, car: MockCar, places: dict[str, tuple[float, float]]) -> None:
    """Observe one stopped vehicle. Expired assignments cannot advance another job."""
    if car.halted or car.drive:
        return
    with fms.store.transaction() as store:
        dispatch = store.open_dispatch_of_vehicle(car.vehicle_id)
        if not dispatch:
            return
        step = store.requests[dispatch.request_id].cargo_step
    if step:
        # MockVehicleLink.arrive snaps to the named map point only after arrival.
        here = next((k for k, p in places.items() if p == (car.x_m, car.y_m)), None)
        if here:
            confirm(
                fms.ctx,
                CargoObservation(
                    car.vehicle_id, dispatch.id, f'CART-{dispatch.id}', here, step
                ),
            )
    elif kind := _PASSENGER.get(car.state):
        try:
            fms.perception.on_passenger_check(
                dispatch.request_id,
                car.vehicle_id,
                kind,
                CheckResult.CONFIRMED,
                f'sim-{dispatch.id}-{kind}',
            )
        except RideError as error:
            _log.debug('Simulated %s refused: %s', kind, error)
