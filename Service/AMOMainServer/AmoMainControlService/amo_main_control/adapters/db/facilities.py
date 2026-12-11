"""Read and update facility_uses using the active map and the FMS transaction."""

from datetime import datetime

from amo_main_control.adapters.db.requests import RequestRepository
from amo_main_control.adapters.db.rows import Connection
from amo_main_control.domain.facility import Allocation


class Facilities:
    def __init__(self, places: RequestRepository):
        self.places = places

    def load(self, conn: Connection) -> dict[int, Allocation]:
        """Restore open reservations and last source times across a process restart."""
        rows = conn.execute("""
            SELECT u.id,u.vehicle_id,p.place_key,u.reason_code,u.allocated_at,
                   u.status,u.entered_at,u.released_at,
                   (SELECT details->>'at' FROM operation_events
                    WHERE vehicle_id=u.vehicle_id AND producer='MAIN_CONTROL'
                    AND left(event_type,5)='SLOT_' AND received_at>=u.allocated_at
                    ORDER BY id DESC LIMIT 1)
            FROM facility_uses u JOIN places p ON p.id=u.place_id
            WHERE u.released_at IS NULL
        """).fetchall()
        return {
            r[0]: Allocation(*r[:8], datetime.fromisoformat(r[8]) if r[8] else None)
            for r in rows
        }

    def insert(self, conn: Connection, a: Allocation) -> None:
        """Persist allocation against this map's unique place identifier."""
        conn.execute(
            """
            INSERT INTO facility_uses(id,place_id,vehicle_id,status,allocated_at,reason_code)
            VALUES (%s,%s,%s,%s,%s,%s)""",
            (
                a.id,
                self.places.place_id(conn, a.place),
                a.vehicle_id,
                a.status,
                a.allocated,
                a.purpose,
            ),
        )

    def update(self, conn: Connection, a: Allocation) -> None:
        """Record entry and sensor-confirmed departure independently."""
        conn.execute(
            """UPDATE facility_uses SET status=%s,entered_at=%s,released_at=%s
                        WHERE id=%s""",
            (a.status, a.entered, a.released, a.id),
        )
