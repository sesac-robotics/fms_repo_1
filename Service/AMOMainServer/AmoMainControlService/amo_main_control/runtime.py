"""Build what main() serves from the settings.

| AMO_DB_DSN | AMO_SIMULATION | Result                                             |
|------------|----------------|----------------------------------------------------|
| unset      | unset          | health check only                                  |
| unset      | 1              | mock FMS in memory, admin@amo.local if a dev pass- |
|            |                | word is given, random JWT key per run              |
| set        | unset          | sign-in and snapshot from the database, no vehicles|
| set        | 1              | mock FMS writing to that database (throw-away only)|

Operator commands need vehicles, so they answer 503 until a link exists.
"""

from __future__ import annotations

import logging
import secrets
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime

from amo_main_control.adapters.db.accounts import PgAccounts
from amo_main_control.adapters.db.snapshot import PgOperations
from amo_main_control.adapters.db.store import PgStore
from amo_main_control.adapters.http.staff_routes import StaffApi
from amo_main_control.adapters.mock.accounts import MemoryAccounts
from amo_main_control.adapters.mock.mock_vehicle import MockVehicleLink
from amo_main_control.adapters.mock.simulator import (
    GRAPH,
    SIM_PLACES,
    SimSettings,
    Simulator,
)
from amo_main_control.adapters.mock.trips import LaneRoutes
from amo_main_control.application.auth import AuthService
from amo_main_control.application.fms import Fms
from amo_main_control.application.snapshot import MemoryOperations
from amo_main_control.application.store import Store
from amo_main_control.config import Settings

_log = logging.getLogger(__name__)
DEV_ADMIN_EMAIL = 'admin@amo.local'


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Runtime:
    staff: StaffApi | None = None
    simulator: Simulator | None = None


def build(settings: Settings, stack: ExitStack) -> Runtime:
    if not settings.db_dsn and not settings.simulation:
        return Runtime()
    secret = settings.jwt_secret
    if not secret:
        if settings.db_dsn:
            raise ConfigError('AMO_JWT_SECRET is required with AMO_DB_DSN')
        secret = secrets.token_urlsafe(48)
        _log.warning('No AMO_JWT_SECRET: sign-ins end when this process stops')
    if settings.db_dsn:
        accounts = stack.enter_context(PgAccounts(settings.db_dsn))
        operations = stack.enter_context(PgOperations(settings.db_dsn))
    else:
        accounts, operations = _memory_accounts(settings), None
    auth = AuthService(accounts, secret, settings.session_ttl_s)
    if not settings.simulation:
        return Runtime(StaffApi(auth, operations))
    fms, simulator = _simulation(settings, stack)
    if operations is None:
        operations = MemoryOperations(fms.store, signals=simulator.signals.snapshot)
    return Runtime(StaffApi(auth, operations, fms.operator), simulator)


def _memory_accounts(settings: Settings) -> MemoryAccounts:
    accounts = MemoryAccounts()
    if settings.dev_password:
        accounts.add(DEV_ADMIN_EMAIL, 'Dev Admin', 'ADMIN', settings.dev_password)
        _log.info('Dev account %s added (memory only)', DEV_ADMIN_EMAIL)
    else:
        _log.warning('No AMO_DEV_PASSWORD: nobody can sign in to the simulation')
    return accounts


def _simulation(settings: Settings, stack: ExitStack) -> tuple[Fms, Simulator]:
    store: Store = Store()
    if settings.db_dsn:
        _log.warning('Simulation writes mock vehicles to the database in AMO_DB_DSN')
        store = PgStore(settings.db_dsn)
        stack.callback(store.close)
    link = MockVehicleLink(SIM_PLACES)
    sim_settings = SimSettings(ride_every_s=settings.sim_ride_every_s)
    routes = LaneRoutes(GRAPH, speed_mps=sim_settings.speed_mps)
    fms = Fms(link, routes, lambda: datetime.now(UTC), store=store)
    link.attach(fms.reports, fms.links)
    simulator = Simulator(fms, link, sim_settings)
    simulator.start()
    return fms, simulator
