"""Serve the restored Vue dashboard on its own loopback origin for one simulation."""

import asyncio
import secrets
import shutil
from contextlib import AsyncExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from admin_gateway import attach_admin
from clients import HOST, loopback_http, staff_call
from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse

DIST = Path('Service/WebServer/AmoWebService/frontend/admin/dist')


async def browser_url(
    stack: AsyncExitStack,
    staff: int,
    password: str,
    assets: Path = DIST,
    *,
    ready: asyncio.Event | None = None,
) -> str:
    """Return a single-use launch URL. Keep IF-03 credentials inside this process."""
    if not (assets / 'index.html').is_file():
        raise RuntimeError('Build Admin Web before starting the demo.')
    login = await staff_call(
        staff,
        '/api/auth/login',
        body={'email': 'admin@amo.local', 'password': password},
    )
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    ticket = secrets.token_urlsafe(32)
    capability = secrets.token_urlsafe(32)
    opened = False
    connected = False

    @app.get('/launch/{key}')
    async def launch(key: str) -> RedirectResponse:
        nonlocal opened
        if opened or not secrets.compare_digest(key.encode(), ticket.encode()):
            raise HTTPException(404)
        opened = True
        # Fragments stay in the browser. The Vue app clears this one on entry.
        return RedirectResponse(
            f'/#demo={capability}',
            status_code=303,
            headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'},
        )

    def notify() -> None:
        nonlocal connected
        if not connected:
            print('Admin Web connected to Python Main Control.')
            connected = True
            if ready is not None:
                ready.set()

    attach_admin(
        app,
        staff,
        assets,
        demo_session=(capability, login['token']),
        on_snapshot=notify,
    )
    port = await stack.enter_async_context(loopback_http(app))
    return f'http://{HOST}:{port}/launch/{ticket}'


async def _close_browser(proc: asyncio.subprocess.Process) -> None:
    """Close only the Chrome process that owns the temporary demo profile."""
    if proc.returncode is None:
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except TimeoutError:
            proc.kill()
            await proc.wait()


async def open_admin(stack: AsyncExitStack, staff: int, password: str) -> int | None:
    """Open a private Chrome window or the default browser and verify its first poll."""
    ready = asyncio.Event()
    url = await browser_url(stack, staff, password, ready=ready)
    chrome = shutil.which('google-chrome')
    if chrome:
        profile = stack.enter_context(TemporaryDirectory(prefix='amo-admin-demo-'))
        args = [
            chrome,
            f'--user-data-dir={profile}',
            '--ozone-platform=x11',  # Let the same window manager arrange all three apps.
            '--no-first-run',
            '--no-default-browser-check',
            '--disable-background-networking',
            '--window-size=1440,960',
            f'--app={url}',
        ]
    else:
        args = ['gio', 'open', url]
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    if chrome:
        stack.push_async_callback(_close_browser, proc)
    elif await proc.wait():
        raise RuntimeError('Set a default browser to open Admin Web.')
    try:
        await asyncio.wait_for(ready.wait(), timeout=18)
    except TimeoutError as error:
        raise RuntimeError(
            'Admin Web did not connect. Check the desktop browser.'
        ) from error
    return proc.pid if chrome else None
