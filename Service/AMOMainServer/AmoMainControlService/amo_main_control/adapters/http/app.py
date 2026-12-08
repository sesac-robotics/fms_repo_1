"""FastAPI app factory.

Route handlers are plain `def` functions; FastAPI runs them in a worker thread.
"""

from __future__ import annotations

from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title='AMoDE Main Control', version='0.1.0')

    @app.get('/api/health')
    def health() -> dict[str, str]:
        return {'status': 'UP'}

    return app
