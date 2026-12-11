"""Run real passenger HTTP, IF-02 and IF-03 TCP, and internal Vision HTTP on loopback."""

from __future__ import annotations

import asyncio
import os
import socket
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import replace
from typing import TYPE_CHECKING
from unittest.mock import patch

import gateway
import uvicorn
from amo_admin.net.frame import decode_response, encode_request, frame_size
from amo_main_control.adapters.http.app import create_app
from amo_main_control.adapters.http.passenger_routes import PASSENGER_ROUTES
from amo_main_control.adapters.http.vision import vision_router
from amo_main_control.adapters.tcp.gateway import FMS_ROUTES, TcpGateway, routes
from amo_main_control.runtime import Runtime
from fastapi import FastAPI

if TYPE_CHECKING:
    from amo_main_control.adapters.ros.signals import SignalLink

HOST = '127.0.0.1'


@asynccontextmanager
async def loopback_http(app: FastAPI) -> AsyncIterator[int]:
    """Yield a private ephemeral port until the owning stack closes the listener."""
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        server = uvicorn.Server(
            uvicorn.Config(app, log_level='error', access_log=False, lifespan='off')
        )
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError('HTTP server exited')
                    await asyncio.sleep(0.01)
            yield sock.getsockname()[1]
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, 5)


async def client_ports(stack: AsyncExitStack, runtime: Runtime) -> tuple[int, int]:
    """Serve Android and FMS on temporary loopback ports owned by the caller."""
    dashboard = TcpGateway(create_app(runtime.staff), routes(FMS_ROUTES), HOST, 0)
    passenger = TcpGateway(
        create_app(passenger=runtime.passenger), routes(PASSENGER_ROUTES), HOST, 0
    )
    for endpoint in (dashboard, passenger):
        await endpoint.start()
        stack.push_async_callback(endpoint.close)
    stack.enter_context(
        patch.dict(os.environ, AMO_PASSENGER_TCP_PORT=str(passenger.port))
    )
    port = await stack.enter_async_context(loopback_http(gateway.app))
    return port, dashboard.port


async def listeners(
    stack: AsyncExitStack, runtime: Runtime, signal: SignalLink, key: str
) -> tuple[int, int, int]:
    """Add the signal board and Vision observations for the six-step ROS test."""
    staff = replace(runtime.staff, signals={signal.board: signal.send})
    port, dashboard = await client_ports(stack, replace(runtime, staff=staff))
    internal = create_app()
    internal.include_router(vision_router(runtime.fleet.perception, key))
    vision = await stack.enter_async_context(loopback_http(internal))
    return port, vision, dashboard


async def staff_call(
    port: int, path: str, token: str = '', body: dict | None = None
) -> dict:
    """Use the staff application's real request encoder and response parser."""
    async with asyncio.timeout(5):
        reader, writer = await asyncio.open_connection(HOST, port)
        try:
            writer.write(encode_request('POST' if body else 'GET', path, token, body))
            await writer.drain()
            prefix = await reader.readexactly(4)
            status, value = decode_response(
                prefix + await reader.readexactly(frame_size(prefix))
            )
            if status not in (200, 202):
                raise RuntimeError(f'Staff API {path} returned {status}.')
            return value
        finally:
            writer.close()
            await writer.wait_closed()


async def capture_fms(port: int, request: int) -> None:
    """Verify an offscreen PyQt session and save its final operations view."""
    proc = await asyncio.create_subprocess_exec(
        'UI/MainControllerPC/AMOAdmin/.venv/bin/python',
        '-B',
        'tests/integration/fleet/dashboard.py',
        str(port),
        str(request),
        env=dict(
            os.environ,
            QT_QPA_PLATFORM='offscreen',
            PYTHONPATH='UI/MainControllerPC/AMOAdmin',
        ),
    )
    try:
        if await asyncio.wait_for(proc.wait(), 15):
            raise RuntimeError('PyQt snapshot failed')
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


@asynccontextmanager
async def android(port: int):
    """Use the app's Kotlin API on the JVM. Never access an Android device."""
    process = await asyncio.create_subprocess_exec(
        './gradlew',
        '--console=plain',
        '--max-workers=3',
        '-q',
        ':app:testDebugUnitTest',
        '--tests',
        'com.amo.passenger.FleetTest',
        '--rerun',
        cwd='UI/UserMobile/AndroidApp',
        env=dict(os.environ, AMO_TEST_GATEWAY_PORT=str(port)),
    )
    try:
        yield process
        async with asyncio.timeout(45):
            assert await process.wait() == 0, 'Kotlin trip or logout failed'
    finally:
        if process.returncode is None:
            process.terminate()
            await process.wait()
