from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from openhouse.config import Settings
from openhouse.db import DB
from openhouse.events import EventBus

from .fakes import FakeAlexa

HAVE_FFMPEG = shutil.which("ffmpeg") is not None
needs_ffmpeg = pytest.mark.skipif(not HAVE_FFMPEG, reason="ffmpeg not installed")


@pytest.fixture
def settings(tmp_path) -> Settings:
    s = Settings(data_dir=tmp_path / "data", music_root=tmp_path / "music", public_base_url="https://oh.test",
                 zone_ready_secs=0, launch_timeout_secs=3, skill_verify=False, alexa_enabled=False,
                 watchdog_grace_secs=0.2)
    for d in (s.data_dir, s.log_dir, s.alexa_dir, s.art_cache, s.music_root):
        d.mkdir(parents=True, exist_ok=True)
    return s


@pytest.fixture
def db(settings) -> DB:
    return DB(settings.db_path)


@pytest.fixture
def events() -> EventBus:
    return EventBus()


@pytest.fixture
def fake() -> FakeAlexa:
    return FakeAlexa()


def make_tone(path: Path, seconds: float = 2.0, freq: int = 440, tags: dict | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = []
    for k, v in (tags or {}).items():
        meta += ["-metadata", f"{k}={v}"]
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"sine=frequency={freq}:sample_rate=44100:duration={seconds}", "-ac", "2", *meta,
                    str(path)], check=True)
    return path


@pytest.fixture
def music(settings):
    """A tiny library: 2 albums, 3 + 2 tracks."""
    if not HAVE_FFMPEG:
        pytest.skip("ffmpeg not installed")
    root = settings.music_root
    for n, title in enumerate(["Weight Of The Feather", "Hollow", "Lantern"], 1):
        make_tone(root / "Kingfishr" / "Weight Of The Feather (2026)" / f"{n:02d} - {title}.mp3", 1.0, 300 + n * 50,
                  {"title": title, "artist": "Kingfishr", "album_artist": "Kingfishr",
                   "album": "Weight Of The Feather", "track": str(n), "date": "2026"})
    for n, title in enumerate(["Sultans Of Swing", "Down To The Waterline"], 1):
        make_tone(root / "Dire Straits" / "Dire Straits (1978)" / f"{n:02d} - {title}.flac", 1.0, 500 + n * 50,
                  {"title": title, "artist": "Dire Straits", "album": "Dire Straits", "track": str(n),
                   "date": "1978"})
    (root / "Dire Straits" / "Dire Straits (1978)" / "cover.jpg").write_bytes(b"\xff\xd8\xff\xe0fakejpeg")
    return root
