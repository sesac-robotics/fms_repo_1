"""Settings read from environment variables.

Only what the current stages need. JWT and ROS domain settings are added with the
stages that use them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

# HTTP port for the AI Interface and health checks. The customer app talks to
# the Web Service, which reaches Main Control over TCP (docs/architecture.md).
DEFAULT_HTTP_PORT = 18088


@dataclass(frozen=True, slots=True)
class Settings:
    host: str = '0.0.0.0'
    http_port: int = DEFAULT_HTTP_PORT
    # libpq connection string; may hold a password, so never printed.
    db_dsn: str = field(default='', repr=False)
    dev_token: str = field(default='', repr=False)

    @classmethod
    def from_env(cls) -> Settings:
        port = int(os.environ.get('AMO_HTTP_PORT', str(DEFAULT_HTTP_PORT)))
        if not 1 <= port <= 65535:
            raise ValueError('AMO_HTTP_PORT must be a valid TCP port.')
        return cls(
            host=os.environ.get('AMO_HTTP_HOST', '0.0.0.0'),
            http_port=port,
            db_dsn=os.environ.get('AMO_DB_DSN', ''),
            dev_token=os.environ.get('AMO_DEV_TOKEN', ''),
        )
