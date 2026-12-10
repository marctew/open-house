"""In-process event bus. Feeds SSE (web UI) and the MQTT bridge."""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Any

log = logging.getLogger("openhouse.events")


class EventBus:
    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()
        self.last_error: dict | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: int | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self._loop_thread = threading.get_ident()

    def publish(self, kind: str, **data: Any) -> None:
        ev = {"type": kind, "ts": time.time(), **data}
        if kind == "error":
            self.last_error = ev
        if self.loop is not None and threading.get_ident() != self._loop_thread:
            self.loop.call_soon_threadsafe(self._deliver, ev)   # from the indexer thread
        else:
            self._deliver(ev)

    def _deliver(self, ev: dict) -> None:
        for q in list(self._subs):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(ev)

    def error(self, where: str, message: str, **extra: Any) -> None:
        log.error("%s: %s %s", where, message, extra or "")
        self.publish("error", where=where, message=message, **extra)

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subs.add(q)
        return q

    def close_all(self) -> None:
        """Shutdown: tell every SSE stream to end, so the server isn't kept waiting on them."""
        for q in list(self._subs):
            try:
                q.put_nowait({"type": "_close"})
            except asyncio.QueueFull:
                q.get_nowait()
                q.put_nowait({"type": "_close"})

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)
