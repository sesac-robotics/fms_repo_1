"""Serve internal HTTP, customer TCP and staff TCP with separate route lists."""

from __future__ import annotations

import asyncio
import logging
import threading
from contextlib import AsyncExitStack, ExitStack

import uvicorn

from amo_main_control.adapters.http.app import create_app
from amo_main_control.adapters.http.cargo import cargo_router
from amo_main_control.adapters.http.passenger_routes import PASSENGER_ROUTES
from amo_main_control.adapters.http.vision import vision_router
from amo_main_control.adapters.tcp.gateway import FMS_ROUTES, TcpGateway, routes
from amo_main_control.config import Settings
from amo_main_control.runtime import Runtime, build


async def serve(settings: Settings, runtime: Runtime) -> None:
    internal = create_app()
    if settings.vision_key and runtime.fleet:
        internal.include_router(
            vision_router(runtime.fleet.perception, settings.vision_key)
        )
    if settings.cargo_key and runtime.fleet:
        internal.include_router(cargo_router(runtime.fleet.ctx, settings.cargo_key))
    http = uvicorn.Server(
        uvicorn.Config(internal, host=settings.host, port=settings.http_port)
    )
    async with AsyncExitStack() as stack:
        if runtime.staff is not None:
            gateway = TcpGateway(
                create_app(runtime.staff),
                routes(FMS_ROUTES),
                settings.fms_host,
                settings.fms_port,
            )
            await gateway.start()
            stack.push_async_callback(gateway.close)
        if runtime.passenger is not None:
            passenger = TcpGateway(
                create_app(passenger=runtime.passenger),
                routes(PASSENGER_ROUTES),
                '127.0.0.1',
                settings.passenger_port,
            )
            await passenger.start()
            stack.push_async_callback(passenger.close)
        await http.serve()  # Until Ctrl+C / SIGTERM.


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s'
    )
    settings = Settings.from_env()
    with ExitStack() as stack:
        runtime = build(settings, stack)
        stop = threading.Event()
        if runtime.simulator is not None:
            worker = threading.Thread(
                target=runtime.simulator.run, args=(stop,), name='sim', daemon=True
            )
            worker.start()
            stack.callback(worker.join, 5)
            stack.callback(stop.set)  # Runs before join (last in, first out).
        try:
            asyncio.run(serve(settings, runtime))
        except KeyboardInterrupt:
            pass  # Ctrl+C: uvicorn has shut down; the stack stops the rest.


if __name__ == '__main__':
    main()
