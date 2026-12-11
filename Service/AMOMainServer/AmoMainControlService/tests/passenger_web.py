"""Loopback transport through the real Web Service gateway into Main Control."""

import importlib.util
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest

from amo_main_control.adapters.http.app import create_app
from amo_main_control.adapters.http.passenger_routes import PASSENGER_ROUTES
from amo_main_control.adapters.tcp.gateway import TcpGateway, routes
from amo_main_control.runtime import Runtime


def _gateway_app():
    path = Path(__file__).resolve().parents[3] / 'WebServer/AmoWebService/gateway.py'
    spec = importlib.util.spec_from_file_location('passenger_gateway', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app


@asynccontextmanager
async def passenger_web(
    runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[httpx.AsyncClient]:
    """Own both ends of a temporary customer TCP connection on a random port."""
    gateway = TcpGateway(
        create_app(passenger=runtime.passenger),
        routes(PASSENGER_ROUTES),
        '127.0.0.1',
        0,
    )
    await gateway.start()
    try:
        monkeypatch.setenv('AMO_PASSENGER_TCP_PORT', str(gateway.port))
        transport = httpx.ASGITransport(app=_gateway_app())
        async with httpx.AsyncClient(
            transport=transport, base_url='http://test'
        ) as app:
            yield app
    finally:
        await gateway.close()
