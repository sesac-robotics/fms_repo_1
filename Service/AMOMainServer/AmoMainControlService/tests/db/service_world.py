"""A non-scripted PG fleet. Only the test supplies vehicle reports and evidence."""

from contextlib import ExitStack
from datetime import UTC, datetime

import psycopg
from fastapi.testclient import TestClient
from fms_world import Clock

from amo_main_control.adapters.db.store import PgStore
from amo_main_control.adapters.http.app import create_app
from amo_main_control.adapters.http.cargo import cargo_router
from amo_main_control.adapters.http.vision import vision_router
from amo_main_control.adapters.mock.mock_vehicle import MockVehicleLink
from amo_main_control.adapters.mock.simulator import GRAPH, SIM_PLACES
from amo_main_control.adapters.mock.trips import LaneRoutes
from amo_main_control.application.auth import hash_password
from amo_main_control.application.fms import Fms
from amo_main_control.config import Settings
from amo_main_control.runtime import Runtime, build

RENT = dict(pickup='S1', rentalDurationS=60, serviceType='RENT', idempotencyKey='rent')
CARGO = dict(pickup='S1', destination='S2', serviceType='CARGO', idempotencyKey='cargo')
TAXI = dict(pickup='S1', destination='S2', idempotencyKey='taxi')
VISION_KEY = 'vision-test-' * 4
CARGO_KEY = 'cargo-test-' * 4


def seed(database: str) -> Settings:
    """Create passenger profiles only in the fixture's disposable database."""
    with psycopg.connect(database) as conn:
        for user in (1, 2):
            conn.execute(
                """INSERT INTO amo_accounts
                (name, email, password_hash, role, status, profile_user_id)
                VALUES ('Test', %s, %s, 'PASSENGER', 'ACTIVE', %s)""",
                (f'p{user}@example.test', hash_password('private'), user),
            )
    return Settings(db_dsn=database, jwt_secret='private-test-' * 4)


def customer(runtime: Runtime, stack: ExitStack, user: int = 1) -> TestClient:
    """Sign in through the passenger API, independent of staff and internal APIs."""
    app = create_app(passenger=runtime.passenger)
    client = stack.enter_context(TestClient(app))
    response = client.post(
        '/api/auth/login',
        json={'email': f'p{user}@example.test', 'password': 'private'},
    )
    client.headers['Authorization'] = 'Bearer ' + response.json()['token']
    return client


class ServiceWorld:
    """Keep the vehicle epoch while reopening the real writer and authentication."""

    def __init__(self, database: str, stack: ExitStack) -> None:
        self.settings = seed(database)
        self.sessions = stack.enter_context(ExitStack())
        self.clock = Clock()
        self.clock.t = datetime.now(UTC)
        self.link = MockVehicleLink(SIM_PLACES)
        self.restart()
        self.fms.add_vehicle('TEST-01')
        self.vehicle = self.link.connect('TEST-01', 'DEPOT').vehicle_id
        self.link.publish_status()
        self.link.finish_charging(self.vehicle)

    def restart(self) -> None:
        """Reopen durable state with no new handover or simulated passenger."""
        self.sessions.close()
        store = PgStore(self.settings.db_dsn, GRAPH.version)
        self.sessions.callback(store.close)
        store.ensure_map()
        self.fms = Fms(self.link, LaneRoutes(GRAPH, 0.1), self.clock, store=store)
        self.link.attach(self.fms.reports, self.fms.links)
        self.runtime = build(self.settings, self.sessions, fleet=self.fms)
        self.app = customer(self.runtime, self.sessions)
        internal = create_app()
        internal.include_router(vision_router(self.fms.perception, VISION_KEY))
        internal.include_router(cargo_router(self.fms.ctx, CARGO_KEY))
        self.internal = self.sessions.enter_context(TestClient(internal))

    def arrive(self) -> None:
        """Acknowledge the pending drive, report arrival, then accept a wait."""
        self.link.pump()
        assert self.link.cars[self.vehicle].drive
        self.link.arrive(self.vehicle)
        self.link.pump()

    def vision(self, kind: str, expected: int = 204) -> None:
        """Send a fresh trusted boarding or alighting confirmation."""
        instant = self.clock().isoformat()
        payload = dict(
            kind='BOARDING',
            vehicleId=self.vehicle,
            tripId=self.request,
            profileUserId=1,
            checkKind=kind,
            result='CONFIRMED',
            resultKey=kind,
            observationKey=kind,
            observedAt=instant,
            checkedAt=instant,
        )
        result = self.internal.post(
            '/internal/vision/observations',
            json=payload,
            headers={'X-AMO-Vision-Key': VISION_KEY},
        )
        assert result.status_code == expected, result.text

    def book(self, body: dict) -> None:
        """Submit via IF-01 and assert a real dispatch is assigned."""
        response = self.app.post('/api/rides', json=body)
        assert response.status_code == 201, response.text
        self.request = int(response.json()['ride']['id'])
        self.dispatch = self.fms.store.open_dispatch_of_request(self.request).id

    def history(self) -> dict:
        """Return the current passenger's newest recorded booking."""
        return self.app.get('/api/me/trips').json()['trips'][0]
