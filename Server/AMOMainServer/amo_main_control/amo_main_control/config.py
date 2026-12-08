"""Settings read from environment variables.

Only what the current stages need. DB, JWT and ROS domain settings are added
with the stages that use them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_APP_PORT = 18085  # Mobile app HTTP port, kept from the Java gateway.


@dataclass(frozen=True, slots=True)
class Settings:
    host: str = '0.0.0.0'
    app_port: int = DEFAULT_APP_PORT

    @classmethod
    def from_env(cls) -> Settings:
        port = int(os.environ.get('AMO_APP_PORT', str(DEFAULT_APP_PORT)))
        if not 1 <= port <= 65535:
            raise ValueError('AMO_APP_PORT must be a valid TCP port.')
        return cls(host=os.environ.get('AMO_APP_HOST', '0.0.0.0'), app_port=port)
