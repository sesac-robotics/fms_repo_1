"""Forward the Android HTTP contract to the Main Control passenger TCP port."""

import asyncio
import json
import os
from base64 import b64decode, b64encode
from binascii import Error as Base64Error

from fastapi import FastAPI, HTTPException, Request, Response

MAX_FRAME = 1024 * 1024
TIMEOUT_S = 8

app = FastAPI(title='AMoDE Passenger Gateway', docs_url=None, redoc_url=None)
ROUTES = (
    ('GET', '/api/health'),
    ('POST', '/api/auth/login'),
    ('GET', '/api/auth/me'),
    ('POST', '/api/auth/logout'),
    ('GET', '/api/me/trips'),
    ('POST', '/api/rides'),
    ('POST', '/api/rides/rental/destination'),
    ('POST', '/api/rides/rental/return'),
)


async def forward(request: Request) -> Response:
    """Forward one bounded JSON request, preserving upstream status and body."""
    return await relay(request, int(os.environ.get('AMO_PASSENGER_TCP_PORT', '18086')))


async def relay(
    request: Request,
    port: int,
    *,
    path: str | None = None,
    authorization: str | None = None,
) -> Response:
    """Forward the allowlisted path to one loopback listener with bounded frames."""
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_FRAME * 3 // 4:
            raise HTTPException(413, 'FRAME_TOO_LARGE')
        body.extend(chunk)
    headers = {
        name: [request.headers[name]]
        for name in ('authorization', 'content-type')
        if name in request.headers
    }
    if authorization is not None:
        headers['authorization'] = [authorization]
    target = path or request.url.path
    if request.url.query:
        target += '?' + request.url.query
    payload = json.dumps(
        {
            'method': request.method,
            'path': target,
            'headers': headers,
            'body': b64encode(body).decode(),
        }
    ).encode()
    if len(payload) > MAX_FRAME:
        raise HTTPException(413, 'FRAME_TOO_LARGE')
    return await _exchange(payload, port)


async def _exchange(payload: bytes, port: int) -> Response:
    try:
        async with asyncio.timeout(TIMEOUT_S):
            reader, writer = await asyncio.open_connection('127.0.0.1', port)
            try:
                writer.write(len(payload).to_bytes(4, 'big') + payload)
                await writer.drain()
                size = int.from_bytes(await reader.readexactly(4), 'big')
                if not 0 < size <= MAX_FRAME:
                    raise ValueError('invalid response size')
                answer = json.loads(await reader.readexactly(size))
                status = answer['status']
                if type(status) is not int or not 200 <= status <= 599:
                    raise ValueError('invalid response status')
                body = b64decode(answer['body'], validate=True)
                return Response(body, status_code=status, media_type='application/json')
            finally:
                writer.close()
                await writer.wait_closed()
    except TimeoutError as error:
        raise HTTPException(504, 'MAIN_CONTROL_TIMEOUT') from error
    except (
        OSError,
        asyncio.IncompleteReadError,
        ValueError,
        KeyError,
        TypeError,
        Base64Error,
        RecursionError,
    ) as error:
        raise HTTPException(502, 'MAIN_CONTROL_UNAVAILABLE') from error


for method, path in ROUTES:
    app.add_api_route(path, forward, methods=[method], include_in_schema=False)
