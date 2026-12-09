import base64

from openhouse.sources.airplay_meta import MetaParser
from openhouse.sources.connect import shairport_conf


def item(typ, code, data=None):
    h = lambda s: s.encode().hex()
    out = f"<item><type>{h(typ)}</type><code>{h(code)}</code><length>{len(data or b'')}</length>"
    if data:
        out += f"\n<data encoding=\"base64\">\n{base64.b64encode(data).decode()}</data>"
    return out + "</item>\n"


def test_parses_fields_and_art_across_chunks(tmp_path):
    meta = {}
    p = MetaParser(meta, tmp_path / "a.img", "/art/receiver/airplay/2")
    stream = (item("ssnc", "mdst") + item("core", "minm", "Hello – Live".encode()) +
              item("core", "asar", b"Adele") + item("core", "asal", b"25") + item("ssnc", "mden") +
              item("ssnc", "PICT", b"\xff\xd8\xff jpeg"))
    cut = len(stream) // 2
    p.feed(stream[:cut])
    assert p.feed(stream[cut:]) is True
    assert meta == {"title": "Hello – Live", "artist": "Adele", "album": "25",
                    "art": "/art/receiver/airplay/2?v=1"}
    assert (tmp_path / "a.img").read_bytes().startswith(b"\xff\xd8")
    # a new track clears the stale cover until its own PICT arrives
    assert p.feed(item("core", "minm", b"Next")) is True
    assert meta["title"] == "Next" and meta["art"] is None
    assert p.feed(item("core", "minm", b"Next")) is False


def test_conf_enables_metadata():
    c = shairport_conf("Z", 7002, 6110, "hook", "/d/1.meta")
    assert 'pipe_name = "/d/1.meta"' in c and 'include_cover_art = "yes"' in c


def test_pipe_reads_from_a_real_fifo(tmp_path):
    import asyncio
    import os

    from openhouse.sources.airplay_meta import MetaPipe

    async def run():
        meta, hits = {}, []
        pipe = MetaPipe(tmp_path / "z.meta", MetaParser(meta, tmp_path / "a.img", "/x"), lambda: hits.append(1))
        pipe.open()
        fd = os.open(tmp_path / "z.meta", os.O_WRONLY | os.O_NONBLOCK)
        os.write(fd, item("core", "minm", b"Song").encode())
        os.close(fd)
        await asyncio.sleep(0.2)
        pipe.close()
        return meta, hits

    meta, hits = asyncio.run(run())
    assert meta["title"] == "Song" and hits
