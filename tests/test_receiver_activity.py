import asyncio
import sys

from openhouse.sources import connect
from openhouse.sources.connect import Receiver


def test_pcm_starts_and_silence_stops(monkeypatch):
    monkeypatch.setattr(connect, "IDLE_SECS", 0.5)
    events = []
    # Writes PCM for ~0.6 s, goes quiet, then stays alive (like shairport after a pause).
    script = ("import sys,time\n"
              "for _ in range(6):\n sys.stdout.buffer.write(b'\\0'*17640); sys.stdout.flush(); time.sleep(0.1)\n"
              "time.sleep(30)\n")

    async def run():
        r = Receiver("airplay", {"id": 3, "name": "Test"}, [sys.executable, "-c", script])
        r.on_activity = lambda kind, zid, ev: events.append((kind, zid, ev))
        r.start()
        await asyncio.sleep(2.5)
        await r.close()

    asyncio.run(run())
    assert events == [("airplay", 3, "start"), ("airplay", 3, "stop")]
