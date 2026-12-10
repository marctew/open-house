"""Constants for the Open House integration."""
from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "open_house"
MANUFACTURER: Final = "marctew"
FRONTEND_VERSION: Final = "1.3.0"   # cache-busts the dashboard strategy JS

CONF_TOKEN: Final = "token"

POLL_INTERVAL: Final = timedelta(seconds=60)
SSE_BACKOFF_MIN: Final = 1.0
SSE_BACKOFF_MAX: Final = 60.0
