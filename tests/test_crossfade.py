from __future__ import annotations

from array import array

from openhouse.sources.library import LibrarySource, Queue, mix_s16

from .conftest import make_tone, needs_ffmpeg


def test_mix_s16_fades_a_to_b():
    a = array("h", [10000, 10000] * 100).tobytes()
    b = array("h", [-10000, -10000] * 100).tobytes()
    start = array("h", mix_s16(a, b, 0, 100))
    end = array("h", mix_s16(a, b, 99, 100))
    assert start[0] == 10000 and end[-1] < -9000


async def drain(src) -> int:
    n = 0
    while True:
        d = await src.read(17640)
        if not d:
            return n
        n += len(d)


def tracks(tmp_path, same_album: bool):
    out = []
    for i in (1, 2):
        p = make_tone(tmp_path / f"t{i}.mp3", 3.0, 300 + 200 * i)
        out.append({"id": i, "path": str(p), "title": f"T{i}", "duration": 3.0, "track_no": i,
                    "album_id": 1 if same_album else i})
    return out


@needs_ffmpeg
async def test_crossfade_overlaps_tracks(tmp_path):
    q = Queue()
    q.replace(tracks(tmp_path, same_album=False))
    src = LibrarySource(q, crossfade=lambda: 1.0)
    changes = []
    src.on_track_change = lambda t: changes.append(t["title"])
    await src.start()
    secs = await drain(src) / 4 / 44100
    assert changes == ["T1", "T2"]
    assert 4.7 < secs < 5.3                        # 3 + 3 - 1 s overlap
    await src.close()


@needs_ffmpeg
async def test_no_crossfade_within_an_album(tmp_path):
    q = Queue()
    q.replace(tracks(tmp_path, same_album=True))
    src = LibrarySource(q, crossfade=lambda: 1.0)
    await src.start()
    secs = await drain(src) / 4 / 44100
    assert 5.8 < secs < 6.2                        # gapless, no overlap
    await src.close()
