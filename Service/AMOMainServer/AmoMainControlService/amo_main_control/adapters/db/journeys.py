"""Project accepted dispatch and confirmation events into trip and cart ledgers."""

from amo_main_control.adapters.db.requests import RequestRepository
from amo_main_control.adapters.db.rows import Connection
from amo_main_control.application.records import Event
from amo_main_control.domain.cargo import LOAD, UNLOAD, CargoStep


def record_progress(conn: Connection, event: Event, places: RequestRepository) -> None:
    """Write only accepted Main Control transitions in the same transaction."""
    if event.producer != 'MAIN_CONTROL' or event.dispatch_id is None:
        return
    ident, kind, now = event.dispatch_id, event.type, event.received_at
    if kind == 'DISPATCH_ASSIGNED':
        conn.execute(
            """INSERT INTO trips(id, dispatch_id, status)
            VALUES (nextval('amo_record_id'), %s, 'ASSIGNED')""",
            (ident,),
        )
    if kind in ('PASSENGER_BOARDING', 'PASSENGER_ALIGHTING'):
        conn.execute(
            """INSERT INTO passenger_checks
                (id, trip_id, check_kind, result, provider_result_key, checked_at, received_at)
            SELECT nextval('amo_record_id'), id, %s, %s, %s, %s, %s FROM trips
            WHERE dispatch_id = %s""",
            (
                kind.removeprefix('PASSENGER_'),
                event.details['result'],
                event.details['resultKey'],
                event.details['checkedAt'],
                now,
                ident,
            ),
        )
    if kind == CargoStep.PICKUP or (
        kind == 'PASSENGER_BOARDING' and event.details.get('result') == 'CONFIRMED'
    ):
        conn.execute(
            """UPDATE trips SET status = 'ON_TRIP', started_at = %s
            WHERE dispatch_id = %s AND started_at IS NULL""",
            (now, ident),
        )
    if kind == CargoStep.LOAD:
        conn.execute(
            """INSERT INTO cargo_jobs(id, trip_id, cart_ref, attach_place_id, detach_place_id, status)
            SELECT nextval('amo_record_id'), id, %s, %s, %s, %s FROM trips
            WHERE dispatch_id = %s""",
            (
                event.details['cartId'],
                places.place_id(conn, LOAD),
                places.place_id(conn, UNLOAD),
                kind,
                ident,
            ),
        )
    elif kind in CargoStep:
        conn.execute(
            """UPDATE cargo_jobs j SET status = %s,
                attached_at = coalesce(%s, attached_at),
                profile_applied_at = coalesce(%s, profile_applied_at),
                detached_at = coalesce(%s, detached_at),
                closed_at = coalesce(%s, closed_at),
                result_code = coalesce(%s, result_code)
            FROM trips t WHERE j.trip_id = t.id AND t.dispatch_id = %s""",
            (
                kind,
                now if kind == CargoStep.COUPLE else None,
                now if kind == CargoStep.LOADED_PROFILE else None,
                now if kind == CargoStep.DECOUPLE else None,
                now if kind == CargoStep.NORMAL_PROFILE else None,
                'COMPLETED' if kind == CargoStep.NORMAL_PROFILE else None,
                ident,
            ),
        )
