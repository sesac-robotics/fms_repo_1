"""Serve Admin Web and its staff-only HTTP to IF-03 bridge on loopback."""

import os
import re
import secrets
from collections.abc import Callable
from pathlib import Path

from amo_main_control.adapters.tcp.admin_paths import BROWSER_ROUTES
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from gateway import relay
from starlette.middleware.trustedhost import TrustedHostMiddleware

DIST = Path(__file__).parent / 'frontend/admin/dist'


def attach_admin(
    app: FastAPI,
    port: int,
    assets: Path,
    *,
    demo_session: tuple[str, str] | None = None,
    on_snapshot: Callable[[], None] | None = None,
) -> None:
    """Mount the built client last. In demo mode only a launch capability is accepted."""
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost'])

    @app.api_route('/api/{resource:path}', methods=['GET', 'POST', 'PUT'])
    async def forward_staff(request: Request) -> Response:
        path = request.url.path
        if not any(
            request.method == method and re.fullmatch(pattern, path)
            for method, pattern in BROWSER_ROUTES
        ):
            raise HTTPException(404 if request.method == 'GET' else 405)
        authorization = None
        if demo_session:
            capability, token = demo_session
            if not secrets.compare_digest(
                request.headers.get('authorization', '').encode(),
                f'Bearer {capability}'.encode(),
            ):
                raise HTTPException(401, 'DEMO_SESSION_REQUIRED')
            if path.startswith('/api/auth/') and path != '/api/auth/me':
                raise HTTPException(403, 'DEMO_SESSION_ONLY')
            authorization = 'Bearer ' + token
        snapshot = path == '/api/operations'
        response = await relay(
            request,
            port,
            path='/api/browser/operations' if snapshot else path,
            authorization=authorization,
        )
        response.headers['Cache-Control'] = 'no-store'
        if snapshot and response.status_code == 200 and on_snapshot:
            on_snapshot()
        return response

    @app.get('/desktop-sign-in')
    async def desktop() -> FileResponse:
        return FileResponse(
            assets / 'index.html', headers={'Referrer-Policy': 'no-referrer'}
        )

    app.mount('/', StaticFiles(directory=assets, html=True), name='admin')


def create_app() -> FastAPI:
    """Create the regular staff client. The caller owns the loopback HTTP listener."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    attach_admin(app, int(os.getenv('AMO_FMS_PORT', '18087')), DIST)
    return app
