"""Fresh IF-05 poses may supply an ETA without a simulator route measurement."""

from dataclasses import replace
from math import ceil

import pytest

from amo_main_control.application.ride_service import NotFound
from amo_main_control.domain.enums import ResultCode, StopReason, VehicleState


def test_current_reporting_drive_only_and_no_countdown_reset_on_reads(world):
    fms, link, clock, car, _ = world
    fms.ctx.routes.map_frame = ('schematic', 'v0.2')
    request = fms.rides.request_ride(1, 'new', 'S1', 'S2')
    link.pump()
    active = car.drive.dispatch_id

    def observe(**changes):
        sample = replace(car.status(None), dispatch_id=active, speed_mps=0.1)
        return fms.reports.on_status(replace(sample, **changes))

    def view():
        return fms.rides.passenger_trip(1, request.id)

    def hidden():
        trip = view()
        assert trip.arrival_eta_s is trip.arrival_target is None

    hidden()
    assert observe(dispatch_id=active + 1) == ResultCode.OTHER_DISPATCH
    hidden()
    assert observe() == ResultCode.APPLIED
    expected = ceil(fms.ctx.routes.from_pose(car.x_m, car.y_m, request.pickup))
    sample = view()
    assert sample.arrival_eta_s == expected and sample.arrival_target == 'PICKUP'
    with pytest.raises(NotFound):
        fms.rides.passenger_trip(2, request.id)
    clock.advance(2)
    assert view().arrival_eta_s == expected
    assert view().vehicle_position.reported_at == sample.vehicle_position.reported_at
    clock.advance(1.1)
    hidden()
    assert view().vehicle_position is None
    for invalid in (
        dict(dispatch_id=None),
        dict(speed_mps=0),
        dict(state=VehicleState.TO_DEST),
        dict(stop_reason=StopReason.INTERSECTION_WAIT),
        dict(extra={'arrivalEtaS': -1}),
        dict(extra={'arrivalEtaS': True}),
        dict(extra={'arrivalEtaS': '4'}),
        dict(extra={'arrivalEtaS': float('nan')}),
    ):
        assert observe(**invalid) == ResultCode.APPLIED
        hidden()
    observe()
    vehicle = fms.store.vehicles[car.vehicle_id]
    for field, value in (
        ('awaiting_restart', True),
        ('connected', False),
        ('position_dispatch_id', -1),
    ):
        before = getattr(vehicle, field)
        setattr(vehicle, field, value)
        hidden()
        setattr(vehicle, field, before)
    assert view().arrival_target == 'PICKUP'
    fms.operator.stop(car.vehicle_id, 1)
    link.pump()
    hidden()
    fms.operator.resume(car.vehicle_id, 1)
    link.pump()
    hidden()
    observe()
    assert view().arrival_target == 'PICKUP'
    link.arrive(car.vehicle_id)
    hidden()
    fms.rides.cancel(request.id, 1)
    hidden()
