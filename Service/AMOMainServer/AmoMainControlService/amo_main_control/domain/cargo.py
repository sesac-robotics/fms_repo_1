"""Ordered cargo evidence required before moving on to the next F-17 stop."""

from enum import StrEnum

from amo_main_control.domain.enums import VehicleState as S


class CargoStep(StrEnum):
    """Each value identifies the next observation, never a vehicle state."""

    LOAD = 'CARGO_LOADED'
    COUPLE = 'CART_COUPLED'
    LOADED_PROFILE = 'LOADED_PROFILE_SET'
    PICKUP = 'CARGO_PICKED_UP'
    DELIVERY = 'CARGO_DELIVERED'
    DECOUPLE = 'CART_DECOUPLED'
    NORMAL_PROFILE = 'NORMAL_PROFILE_SET'


LOAD = 'CARGO_LOAD'
UNLOAD = 'CARGO_UNLOAD'


def expected_stop(step: CargoStep, pickup: str, destination: str) -> tuple[S, str]:
    """Return the required stationary vehicle state and place for an observation."""
    match step:
        case CargoStep.LOAD:
            return S.TO_CARGO_DEPOT, LOAD
        case CargoStep.COUPLE | CargoStep.LOADED_PROFILE:
            return S.COUPLE_WAIT, LOAD
        case CargoStep.PICKUP:
            return S.WAIT_BOARDING, pickup
        case CargoStep.DELIVERY:
            return S.STOPPED_WAIT, destination
        case CargoStep.DECOUPLE | CargoStep.NORMAL_PROFILE:
            return S.DECOUPLE_WAIT, UNLOAD
