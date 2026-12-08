"""Entry point: read settings, build the app and serve the HTTP port.

It only reads the database so far. The FMS itself starts here once it has
vehicles to talk to (Stage 5 mock, Stage 6 ROS 2).
"""

from __future__ import annotations

import uvicorn

from amo_main_control.adapters.db.snapshot import PgOperations
from amo_main_control.adapters.http.app import create_app
from amo_main_control.config import Settings


def main() -> None:
    settings = Settings.from_env()
    if not settings.db_dsn:
        uvicorn.run(create_app(), host=settings.host, port=settings.http_port)
        return
    with PgOperations(settings.db_dsn) as operations:
        app = create_app(operations, settings.dev_token)
        uvicorn.run(app, host=settings.host, port=settings.http_port)


if __name__ == '__main__':
    main()
