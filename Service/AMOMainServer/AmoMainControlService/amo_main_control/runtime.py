"""Build what main() serves from the settings.

| AMO_DB_DSN | AMO_SIMULATION | Result                                             |
|------------|----------------|----------------------------------------------------|
| unset      | unset          | health check only                                  |
| unset      | 1              | mock FMS in memory, admin@amo.local if a dev pass- |
|            |                | word is given, random JWT key per run              |
| set        | unset          | sign-in, history, bookings and queue, no vehicles|
| set        | 1              | mock FMS writing to that database (throw-away only)|

Operator commands need vehicles, so they answer 503 until a link exists.
"""

from __future__ import annotations

import logging
import secrets
from contextlib import ExitStack
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from amo_main_control.adapters.db.accounts import PgAccounts
from amo_main_control.adapters.db.snapshot import PgOperations
from amo_main_control.adapters.db.store import PgStore
from amo_main_control.adapters.http.passenger_routes import PassengerApi
from amo_main_control.adapters.http.staff_routes import StaffApi
from amo_main_control.adapters.mock.accounts import MemoryAccounts
from amo_main_control.adapters.mock.charging import MockChargers
from amo_main_control.adapters.mock.mock_vehicle import MockVehicleLink
from amo_main_control.adapters.mock.simulator import (
    GRAPH,
    SIM_PLACES,
    SimSettings,
    Simulator,
)
from amo_main_control.adapters.mock.trips import LaneRoutes
from amo_main_control.application.auth import AuthService
from amo_main_control.application.context import FmsContext, FmsSettings
from amo_main_control.application.dispatch_service import DispatchService
from amo_main_control.application.fms import Fms
from amo_main_control.application.ride_service import RideService
from amo_main_control.application.snapshot import MemoryOperations
from amo_main_control.application.staff_eta import with_arrivals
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
    passenger: PassengerApi | None = None
    fleet: Fms | None = None


def build(settings: Settings, stack: ExitStack, *, fleet: Fms | None = None) -> Runtime:
    """Assemble clients around the caller-owned fleet or the legacy simulator."""
    if settings.ros_vehicles and (
        fleet is not None or settings.simulation or not settings.db_dsn
    ):
        raise ConfigError('Local ROS requires PostgreSQL and no other fleet')
    if settings.vision_key and settings.vision_key == settings.cargo_key:
        raise ConfigError('Use separate Vision and Cargo credentials')
    if settings.sim_charging_bays and (settings.db_dsn or not settings.simulation):
        raise ConfigError('Presentation bays require an in-memory fleet')
    if fleet is not None and (not settings.db_dsn or settings.simulation):
        raise ConfigError('An external fleet requires its database and no mock fleet')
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
    passenger_auth = AuthService(
        accounts,
        secret,
        settings.session_ttl_s,
        audience='amo-passenger',
        roles=frozenset({'PASSENGER'}),
    )
    if settings.ros_vehicles:
        from amo_main_control.adapters.ros.fleet import start_fleet

        fleet = start_fleet(
            settings.ros_vehicles,
            _store(settings, stack),
            LaneRoutes(GRAPH, 0.1),
            stack,
        )
    if fleet is not None:
        return Runtime(
            StaffApi(auth, with_arrivals(operations, fleet.ctx), fleet.operator),
            passenger=PassengerApi(passenger_auth, fleet.rides),
            fleet=fleet,
        )
    if not settings.simulation:
        store = _store(settings, stack)
        routes = LaneRoutes(GRAPH, speed_mps=0.1)
        ctx = FmsContext(store, None, routes, lambda: datetime.now(UTC))
        rides = RideService(ctx, DispatchService(ctx))
        return Runtime(
            StaffApi(auth, operations), passenger=PassengerApi(passenger_auth, rides)
        )
    fms, simulator = _simulation(settings, stack)
    if isinstance(accounts, MemoryAccounts):
        operations = MemoryOperations(
            fms.store,
            signals=simulator.signals.snapshot,
            passenger_name=accounts.passenger_name,
        )
    return Runtime(
        StaffApi(auth, with_arrivals(operations, fms.ctx), fms.operator),
        simulator,
        PassengerApi(passenger_auth, fms.rides),
        fms,
    )


def _memory_accounts(settings: Settings) -> MemoryAccounts:
    accounts = MemoryAccounts()
    if settings.dev_password:
        accounts.add(DEV_ADMIN_EMAIL, 'Dev Admin', 'ADMIN', settings.dev_password)
        _log.info('Dev account %s added (memory only)', DEV_ADMIN_EMAIL)
    else:
        _log.warning('No AMO_DEV_PASSWORD: nobody can sign in to the simulation')
    return accounts


def _store(settings: Settings, stack: ExitStack) -> PgStore:
    store = PgStore(settings.db_dsn, GRAPH.version)
    stack.callback(store.close)
    store.ensure_map()
    return store


def _simulation(settings: Settings, stack: ExitStack) -> tuple[Fms, Simulator]:
    store: Store = Store()
    if settings.db_dsn:
        _log.warning('Simulation writes mock vehicles to the database in AMO_DB_DSN')
        store = _store(settings, stack)
    link = MockVehicleLink(SIM_PLACES)
    sim_settings = SimSettings(
        ride_every_s=settings.sim_ride_every_s,
        auto_passenger=not (settings.vision_key or settings.cargo_key),
    )
    if settings.sim_charging_bays:
        # The presentation advances two simulation ticks per elapsed wall tick.
        sim_settings = replace(
            sim_settings, board_s=3.5, speed_mps=0.17, clock_rate=2.0
        )
    routes = LaneRoutes(GRAPH, speed_mps=sim_settings.speed_mps)
    mode = FmsSettings(simulated_services=sim_settings.auto_passenger)
    fms = Fms(link, routes, lambda: datetime.now(UTC), mode, store=store)
    link.attach(fms.reports, fms.links)
    simulator = Simulator(fms, link, sim_settings)
    if settings.sim_charging_bays:
        simulator.chargers = MockChargers(fms, link, settings.sim_charging_bays)
    else:
        simulator.start()
    return fms, simulator
