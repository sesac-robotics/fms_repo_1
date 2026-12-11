"""Use the customer projection for staff ETA fields on a matching live snapshot."""

from typing import Any

from amo_main_control.application.context import FmsContext
from amo_main_control.application.passenger_trip import project_trip
from amo_main_control.application.ports import OperationsReader
from amo_main_control.application.snapshot_format import utc


def with_arrivals(read: OperationsReader, ctx: FmsContext) -> OperationsReader:
    """Add only the estimate for the exact vehicle sample in a new IF-03 snapshot.

    A PostgreSQL read can overlap a new position report. Leave the estimate null
    if the dispatch, phase or pose has changed since the snapshot was read.
    """

    def snapshot() -> dict[str, Any]:
        view = read()
        reported = {v['vehicleNo']: v['positionAt'] for v in view['vehicles']}
        with ctx.store.read_live() as store:
            for row in view['requests']:
                if row['dispatchId'] is None:
                    continue
                ride = store.requests.get(row['id'])
                active = store.open_dispatch_of_request(row['id'])
                if not ride or not active or active.id != row['dispatchId']:
                    continue
                trip = project_trip(ctx, ride)
                if (
                    trip.arrival_eta_s is None
                    or trip.vehicle_position is None
                    or trip.vehicle_no != row['vehicleNo']
                    or trip.service_phase != row['servicePhase']
                ):
                    continue
                stamp = utc(trip.vehicle_position.reported_at)
                if stamp == reported.get(trip.vehicle_no):
                    row.update(
                        arrivalEtaS=trip.arrival_eta_s,
                        arrivalTarget=trip.arrival_target,
                        arrivalReportedAt=stamp,
                    )
        return view

    return snapshot
