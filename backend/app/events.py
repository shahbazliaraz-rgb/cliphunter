"""Real-time events over Redis pub/sub → forwarded to browsers by the /ws WebSocket."""
from __future__ import annotations

import json
import logging
import time
from functools import lru_cache
from typing import Any

import redis

from .config import get_settings

CHANNEL = "cliphunter:events"
log = logging.getLogger(__name__)


@lru_cache
def redis_client() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url)


def publish(event: str, **data: Any) -> None:
    try:
        redis_client().publish(CHANNEL, json.dumps({"event": event, "ts": time.time(), **data}, default=str))
    except Exception as e:  # events are best-effort; never break a job over them
        log.debug("publish failed: %s", e)


class Throttle:
    """Rate-limit progress events (and DB writes) to every ``interval`` seconds."""

    def __init__(self, interval: float = 0.5):
        self.interval = interval
        self.last = 0.0

    def ready(self, force: bool = False) -> bool:
        t = time.monotonic()
        if force or t - self.last >= self.interval:
            self.last = t
            return True
        return False
