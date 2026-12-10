"""Media browser for Open House: Radio, Playlists, Artists and Albums from the server's library."""
from __future__ import annotations

import string
from collections.abc import Callable
from typing import Any

from homeassistant.components.media_player import BrowseError, BrowseMedia, MediaClass, MediaType

from .api import OpenHouseClient, OpenHouseError, absolute_url

PAGE = 100                 # albums per page
ARTISTS_FLAT_MAX = 200     # more artists than this: browse them by initial letter
LETTERS = [*string.ascii_uppercase, "#"]

# make a proxied thumbnail URL for an id like "album:12" (MediaPlayerEntity.get_browse_image_url)
ImageUrl = Callable[[str, str], str]

TOP = {
    "radio": ("Radio", MediaClass.DIRECTORY, MediaClass.CHANNEL),
    "playlists": ("Playlists", MediaClass.DIRECTORY, MediaClass.PLAYLIST),
    "artists": ("Artists", MediaClass.DIRECTORY, MediaClass.ARTIST),
    "albums": ("Albums", MediaClass.DIRECTORY, MediaClass.ALBUM),
}


def _dir(content_id: str, title: str, child_class: MediaClass | None = None,
         children: list[BrowseMedia] | None = None) -> BrowseMedia:
    return BrowseMedia(media_class=MediaClass.DIRECTORY, media_content_id=content_id,
                       media_content_type="directory", title=title, can_play=False, can_expand=True,
                       children_media_class=child_class, children=children)


def _station(st: dict[str, Any], base_url: str) -> BrowseMedia:
    return BrowseMedia(media_class=MediaClass.CHANNEL, media_content_id=f"radio:{st['id']}",
                       media_content_type=MediaType.CHANNEL, title=st["name"], can_play=True, can_expand=False,
                       thumbnail=absolute_url(base_url, st.get("logo")))


def _album(a: dict[str, Any], image_url: ImageUrl, with_artist: bool = True) -> BrowseMedia:
    title = a["title"] or "Unknown album"
    if with_artist and a.get("artist"):
        title = f"{title} · {a['artist']}"
    if a.get("year"):
        title = f"{title} ({a['year']})"
    cid = f"album:{a['id']}"
    return BrowseMedia(media_class=MediaClass.ALBUM, media_content_id=cid, media_content_type=MediaType.ALBUM,
                       title=title, can_play=True, can_expand=True, children_media_class=MediaClass.TRACK,
                       thumbnail=image_url(MediaType.ALBUM, cid) if a.get("has_art") else None)


def _artist(a: dict[str, Any]) -> BrowseMedia:
    return BrowseMedia(media_class=MediaClass.ARTIST, media_content_id=f"artist:{a['id']}",
                       media_content_type=MediaType.ARTIST, title=a["name"] or "Unknown artist", can_play=True,
                       can_expand=True, children_media_class=MediaClass.ALBUM)


def _track(t: dict[str, Any], with_artist: bool = False) -> BrowseMedia:
    title = t.get("title") or "Unknown track"
    if t.get("track_no") and not with_artist:
        title = f"{t['track_no']}. {title}"
    if with_artist and t.get("artist"):
        title = f"{title} · {t['artist']}"
    return BrowseMedia(media_class=MediaClass.TRACK, media_content_id=f"track:{t['id']}",
                       media_content_type=MediaType.TRACK, title=title, can_play=True, can_expand=False)


async def async_browse(client: OpenHouseClient, image_url: ImageUrl, content_id: str | None) -> BrowseMedia:
    try:
        return await _browse(client, image_url, content_id)
    except OpenHouseError as err:
        raise BrowseError(f"Open House: {err}") from err
    except (KeyError, ValueError) as err:
        raise BrowseError(f"Can't browse {content_id!r}") from err


async def _browse(client: OpenHouseClient, image_url: ImageUrl, content_id: str | None) -> BrowseMedia:
    if not content_id or content_id == "root":
        children = [_dir(key, title, child) for key, (title, _, child) in TOP.items()]
        return _dir("root", "Open House", MediaClass.DIRECTORY, children)

    kind, _, arg = content_id.partition(":")

    if content_id == "radio":
        stations = await client.radio()
        return _dir("radio", "Radio", MediaClass.CHANNEL, [_station(s, client.base_url) for s in stations])

    if content_id == "playlists":
        pls = await client.playlists()
        children = [BrowseMedia(media_class=MediaClass.PLAYLIST, media_content_id=f"playlist:{p['id']}",
                                media_content_type=MediaType.PLAYLIST, title=p["name"], can_play=True,
                                can_expand=True, children_media_class=MediaClass.TRACK) for p in pls]
        return _dir("playlists", "Playlists", MediaClass.PLAYLIST, children)

    if kind == "playlist":
        pl = await client.playlist(int(arg))
        node = BrowseMedia(media_class=MediaClass.PLAYLIST, media_content_id=content_id,
                           media_content_type=MediaType.PLAYLIST, title=pl["name"], can_play=True,
                           can_expand=True, children_media_class=MediaClass.TRACK,
                           children=[_track(t, with_artist=True) for t in pl.get("tracks") or []])
        return node

    if content_id == "artists":
        stats = await client.library_stats()
        if (stats.get("artists") or 0) <= ARTISTS_FLAT_MAX:
            artists = await client.artists(limit=ARTISTS_FLAT_MAX)
            return _dir("artists", "Artists", MediaClass.ARTIST, [_artist(a) for a in artists])
        return _dir("artists", "Artists", MediaClass.DIRECTORY,
                    [_dir(f"artists:{c}", c, MediaClass.ARTIST) for c in LETTERS])

    if kind == "artists":
        if arg not in LETTERS:
            raise ValueError(arg)
        artists = await client.artists(letter=arg, limit=2000)
        return _dir(content_id, f"Artists: {arg}", MediaClass.ARTIST, [_artist(a) for a in artists])

    if kind == "artist":
        ar = await client.artist(int(arg))
        return BrowseMedia(media_class=MediaClass.ARTIST, media_content_id=content_id,
                           media_content_type=MediaType.ARTIST, title=ar["name"], can_play=True, can_expand=True,
                           children_media_class=MediaClass.ALBUM,
                           children=[_album(a, image_url, with_artist=False) for a in ar.get("albums") or []])

    if content_id == "albums":
        stats = await client.library_stats()
        total = int(stats.get("albums") or 0)
        if total <= PAGE:
            albums = await client.albums(limit=PAGE)
            return _dir("albums", "Albums", MediaClass.ALBUM, [_album(a, image_url) for a in albums])
        pages = [_dir(f"albums:{off}", f"Albums {off + 1}–{min(off + PAGE, total)}", MediaClass.ALBUM)
                 for off in range(0, total, PAGE)]
        return _dir("albums", "Albums", MediaClass.DIRECTORY, pages)

    if kind == "albums":
        offset = int(arg)
        albums = await client.albums(offset=offset, limit=PAGE)
        return _dir(content_id, f"Albums {offset + 1}–{offset + len(albums)}", MediaClass.ALBUM,
                    [_album(a, image_url) for a in albums])

    if kind == "album":
        al = await client.album(int(arg))
        node = _album(al, image_url)
        node.children = [_track(t) for t in al.get("tracks") or []]
        return node

    raise ValueError(content_id)
