"""service_requests: bookings and resumable service progress. Places are stored by id, used by key."""

from __future__ import annotations

from amo_main_control.adapters.db.rows import Connection, enum_or_none, values
from amo_main_control.application.records import RideRequest
from amo_main_control.domain.cargo import CargoStep
from amo_main_control.domain.enums import RequestStatus, ServiceType, WaitReason


class UnknownPlace(LookupError):
    """A pickup or destination is not a place of the configured map version."""


class RequestRepository:
    def __init__(self, map_version: str) -> None:
        self.map_version = map_version

    def load(self, conn: Connection) -> dict[int, RideRequest]:
        rows = conn.execute(
            """
            SELECT r.id, r.user_id, r.idempotency_key, p.place_key, d.place_key,
                   r.received_at, r.status, r.wait_reason_code, r.called_at,
                   r.service_type, r.rental_duration_s, r.rental_remaining_s,
                   r.cargo_step, r.cargo_cart_ref, r.rental_deadline,
                   r.rental_return_requested, r.cargo_arrival_command_id, r.service_managed,
                   r.cargo_evidence_from
            FROM service_requests r
            JOIN places p ON p.id = r.pickup_place_id
            LEFT JOIN places d ON d.id = r.destination_place_id
            WHERE r.service_type = ANY(%s) AND r.status = ANY(%s)
            ORDER BY r.id
            """,
            (values(ServiceType), values(RequestStatus)),
        )
        return {
            row[0]: RideRequest(
                *row[:6],
                status=RequestStatus(row[6]),
                wait_reason=enum_or_none(WaitReason, row[7]),
                called_at=row[8],
                service_type=ServiceType(row[9]),
                rental_duration_s=row[10],
                rental_remaining_s=row[11],
                cargo_step=CargoStep(row[12]) if row[12] else None,
                cart_id=row[13],
                rental_deadline=row[14],
                rental_return_requested=row[15],
                cargo_arrival_command_id=row[16],
                managed=row[17] or row[9] == ServiceType.ONE_WAY,
                cargo_evidence_from=row[18],
            )
            for row in rows
        }

    def insert(self, conn: Connection, r: RideRequest) -> None:
        conn.execute(
            """
            INSERT INTO service_requests (id, user_id, idempotency_key, service_type,
                pickup_place_id, destination_place_id, received_at, source_channel,
                status, wait_reason_code, called_at, rental_duration_s, cargo_step, service_managed)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'APP', %s, %s, %s, %s, %s, true)
            """,
            (
                r.id,
                r.user_id,
                r.idempotency_key,
                r.service_type,
                self.place_id(conn, r.pickup),
                self.place_id(conn, r.destination) if r.destination else None,
                r.received_at,
                r.status,
                r.wait_reason,
                r.called_at,
                r.rental_duration_s,
                r.cargo_step,
            ),
        )

    def update(self, conn: Connection, r: RideRequest) -> None:
        conn.execute(
            """
            UPDATE service_requests SET status = %s, wait_reason_code = %s,
                rental_deadline = %s, rental_remaining_s = %s, rental_return_requested = %s,
                cargo_step = %s, cargo_cart_ref = %s, cargo_arrival_command_id = %s,
                cargo_evidence_from = %s, destination_place_id = coalesce(destination_place_id, %s)
            WHERE id = %s
            """,
            (
                r.status,
                r.wait_reason,
                r.rental_deadline,
                r.rental_remaining_s,
                r.rental_return_requested,
                r.cargo_step,
                r.cart_id,
                r.cargo_arrival_command_id,
                r.cargo_evidence_from,
                self.place_id(conn, r.destination)
                if r.service_type is ServiceType.RENT and r.destination
                else None,
                r.id,
            ),
        )

    def place_id(self, conn: Connection, key: str) -> int:
        """Resolve a shared place on this map or raise UnknownPlace."""
        row = conn.execute(
            """
            SELECT p.id FROM places p JOIN map_versions m ON m.id = p.map_version_id
            WHERE m.version_key = %s AND p.place_key = %s
            """,
            (self.map_version, key),
        ).fetchone()
        if row is None:
            raise UnknownPlace(f'{key} is not on map {self.map_version}')
        return row[0]
