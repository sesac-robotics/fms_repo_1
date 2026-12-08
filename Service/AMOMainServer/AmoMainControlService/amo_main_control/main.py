"""Entry point: read settings, build the app and serve the HTTP port."""

from __future__ import annotations

import uvicorn

from amo_main_control.adapters.http.app import create_app
from amo_main_control.config import Settings


def main() -> None:
    settings = Settings.from_env()
    uvicorn.run(create_app(), host=settings.host, port=settings.http_port)


if __name__ == '__main__':
    main()
