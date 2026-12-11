"""Test the local browser bridge through real HTTP and the separate staff TCP port."""

import asyncio
from contextlib import AsyncExitStack, ExitStack
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from admin_web import browser_url
from clients import client_ports
from live import demo_runtime


def test_browser_session(tmp_path: Path) -> None:
    """Only the one-time browser launch can read the fleet, never send commands."""
    (tmp_path / 'index.html').write_text('demo')
    asyncio.run(_browse(tmp_path))


async def _browse(assets: Path) -> None:
    with ExitStack() as resources:
        runtime = demo_runtime(resources, 'test staff')
        async with AsyncExitStack() as stack:
            mobile, staff = await client_ports(stack, runtime)
            link = await browser_url(stack, staff, 'test staff', assets)
            browser = await stack.enter_async_context(
                httpx.AsyncClient(base_url=link.split('/launch/')[0], trust_env=False)
            )
            assert (await browser.get('/')).text == 'demo'
            assert (await browser.get('/api/operations')).status_code == 401
            assert (await browser.get(link + 'wrong')).status_code == 404
            response = await browser.get(link)
            assert response.status_code == 303
            assert (await browser.get(link)).status_code == 404
            fragment = urlsplit(response.headers['location']).fragment
            assert fragment.startswith('demo=')
            browser.headers['Authorization'] = 'Bearer ' + fragment[5:]
            view = await browser.get('/api/operations')
            assert view.headers['cache-control'] == 'no-store'
            assert view.json()['vehicles'] == runtime.staff.operations()['vehicles']
            assert 'token' not in view.json()
            assert (await browser.post('/api/vehicles/1/stop')).status_code == 405
            assert (await browser.get('/api/me/trips')).status_code == 404
            phone = f'http://127.0.0.1:{mobile}'
            assert (await browser.get(phone + '/api/operations')).status_code == 404
            assert (await browser.get(phone + '/api/me/trips')).status_code == 401
            browser.headers['Authorization'] = 'Bearer old'
            assert (await browser.get('/api/operations')).status_code == 401
