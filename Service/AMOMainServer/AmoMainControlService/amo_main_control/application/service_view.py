"""Consistent IF-01 and IF-03 service labels, independent of vehicle commands."""

from math import ceil

from amo_main_control.domain.enums import RequestStatus, ServiceType
from amo_main_control.domain.enums import VehicleState as S


def phase(service: str, status: str, state: str | None) -> str:
    """Explain the last confirmed vehicle state in the context of this booking."""
    if not state or status not in (RequestStatus.ASSIGNED, RequestStatus.IN_PROGRESS):
        return status
    if state in (S.IDLE, S.CHARGING, S.TO_DEPOT):
        return status
    if service == ServiceType.CARGO:
        if state == S.TO_CARGO_DEPOT and status == RequestStatus.IN_PROGRESS:
            return 'TO_DECOUPLE'
        return {
            S.WAIT_BOARDING: 'WAIT_HANDOFF',
            S.TO_DEST: 'IN_TRANSIT',
            S.STOPPED_WAIT: 'DELIVERING',
        }.get(state, state)
    if service == ServiceType.RENT and state == S.STOPPED_WAIT:
        return 'RETURN_WAIT'  # A voluntary return at a stop before expiry.
    return state


def remaining(seconds: float | None) -> int | None:
    """Show positive partial seconds until expiry and leave unstarted time unknown."""
    return ceil(seconds) if seconds is not None else None
