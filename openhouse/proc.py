"""Ending a child process we no longer want."""
from __future__ import annotations

import asyncio
import logging

log = logging.getLogger("openhouse.proc")


async def end(proc: asyncio.subprocess.Process | None, timeout: float = 5.0) -> None:
    """Kill it and wait for it to go.

    asyncio's wait() only returns once the process has exited *and* its pipes have closed. A pipe with unread output
    in it never reports closed, because asyncio stops reading when its buffer is full. So a decoder that had read
    ahead could never be waited for, and skip, stop and changing source hung. We don't want what's left, so the
    pipes are closed from this end too.
    """
    if proc is None or proc.returncode is not None:
        return
    try:
        proc.kill()
    except ProcessLookupError:
        pass
    transport = getattr(proc, "_transport", None)      # no public way to say "throw the rest away"
    if transport is not None:
        transport.close()
    try:
        await asyncio.wait_for(proc.wait(), timeout)
    except asyncio.TimeoutError:                       # it has been killed: never hold the music up for the paperwork
        log.warning("process %s was killed but didn't report back within %gs", proc.pid, timeout)
