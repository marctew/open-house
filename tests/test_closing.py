"""Closing things that are still running: decoders and encoders with unread output, and timers that stop their own zone."""
from __future__ import annotations

import asyncio

from openhouse.sources.base import FfmpegDecoder
from openhouse.stream.engine import Encoder

from .conftest import make_tone, needs_ffmpeg


@needs_ffmpeg
async def test_a_decoder_that_has_read_ahead_closes(tmp_path):
    """Skipping and changing source close a decoder with plenty left to read. asyncio only counts a process as
    finished once its pipes are, and a full one nobody reads never is."""
    d = FfmpegDecoder(str(make_tone(tmp_path / "long.mp3", 20)))
    await d.open()
    await d.read(4096)
    await asyncio.sleep(0.6)                 # ffmpeg fills the pipe
    await asyncio.wait_for(d.close(), 3)
    await asyncio.wait_for(d.close(), 3)     # and again is harmless


@needs_ffmpeg
async def test_an_encoder_nobody_reads_closes():
    e = Encoder("t")
    await e.start()
    e._out_task.cancel()                     # stop reading while it still has plenty to say
    for _ in range(60):
        e.proc.stdin.write(bytes(range(256)) * 690)
    await asyncio.sleep(1)
    await asyncio.wait_for(e.close(), 3)
