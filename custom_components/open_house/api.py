"""Open House REST/SSE client and the mapping helpers the entity uses.

Nothing in here imports Home Assistant, so it can be tested on its own.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterable, AsyncIterator, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

import aiohttp

_LOGGER = logging.getLogger(__name__)

DEFAULT_URL = "http://192.168.4.103:8790"
LIBRARY_SOURCE = "Library (last played)"   # same wording as the MQTT select
# POST /api/zones/{id}/play body that carries on with the zone's last library queue
LIBRARY_RESUME_SPEC: Mapping[str, Any] = {"type": "library", "resume": True}
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=15)
# The server sends a ": ping" comment every 15 s, so a silent socket for this long is a dead one.
SSE_TIMEOUT = aiohttp.ClientTimeout(total=None, connect=10, sock_read=45)

# media_id prefixes accepted by play_media / produced by browse_media
LIBRARY_KINDS = {"album": "album_id", "artist": "artist_id", "playlist": "playlist_id", "track": "track_id"}


class OpenHouseError(Exception):
    """The server refused a request (bad spec, nothing to resume, Alexa failure...)."""


class OpenHouseConnectionError(OpenHouseError):
    """The server could not be reached or answered with something unexpected."""


class OpenHouseAuthError(OpenHouseError):
    """The server answered 401/403: the API token is missing or wrong."""


def normalise_url(url: str) -> str:
    """'192.168.4.103:8790/' -> 'http://192.168.4.103:8790'. Raises ValueError when hopeless."""
    url = url.strip()
    if not url:
        raise ValueError("empty URL")
    if "://" not in url:
        url = f"http://{url}"
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"not an http(s) URL: {url}")
    return url.rstrip("/")


def absolute_url(base_url: str, path: str | None) -> str | None:
    """Art paths like '/art/album/12' are relative to the server; station logos are already absolute."""
    if not path:
        return None
    if path.startswith(("http://", "https://")):
        return path
    return urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))


# --------------------------------------------------------------------------- media ids
def parse_media_id(media_id: str) -> dict[str, Any]:
    """Turn a play_media id into a play spec for POST /api/zones/{id}/play.

    radio:<station_id>, album:<id>, artist:<id>, playlist:<id>, track:<id>, or a raw http(s) URL.
    """
    media_id = media_id.strip()
    if media_id.startswith(("http://", "https://")):
        return {"type": "radio", "url": media_id, "name": _url_name(media_id)}
    kind, sep, value = media_id.partition(":")
    if not sep or not value:
        raise ValueError(f"unsupported media id {media_id!r}")
    try:
        num = int(value)
    except ValueError as err:
        raise ValueError(f"unsupported media id {media_id!r}") from err
    if kind == "radio":
        return {"type": "radio", "station_id": num}
    if kind in LIBRARY_KINDS:
        return {"type": "library", LIBRARY_KINDS[kind]: num}
    raise ValueError(f"unsupported media id {media_id!r}")


def _url_name(url: str) -> str:
    parts = urlsplit(url)
    tail = parts.path.rstrip("/").rsplit("/", 1)[-1]
    return f"{parts.hostname}/{tail}" if tail else (parts.hostname or "Radio")


# --------------------------------------------------------------------------- zone state
@dataclass(frozen=True)
class NowPlaying:
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    image_url: str | None = None
    duration: float | None = None
    position: float | None = None
    track_id: int | None = None
    album_id: int | None = None
    station_id: int | None = None


@dataclass(frozen=True)
class ZoneView:
    """What the media_player shows for one zone, worked out from a zone dict (REST or SSE)."""

    zone_id: int
    name: str
    state: str                    # playing | buffering | paused | idle
    source_type: str | None       # library | radio | spotify | airplay | None
    source: str | None            # what to show as the media_player source
    volume_level: float | None
    now_playing: NowPlaying = field(default_factory=NowPlaying)
    error: str | None = None
    raw_state: str = "stopped"
    members: tuple[str, ...] = ()         # Echo names
    member_serials: tuple[str, ...] = ()  # Echo serial numbers
    echo: bool = False                    # a one-Echo zone made for an Echo in a zone


# Session states: new | launching | playing | paused | idle | stopped | failed; "stopped" with no session.
# A stopped zone is "idle", not "off": HA hides the source list and volume of a player that's off, and a
# stopped zone is still ready to play (there is nothing to switch on).
_STATE_MAP = {
    "playing": "playing",
    "launching": "buffering",
    "new": "buffering",
    "paused": "paused",
    "idle": "idle",          # the queue ran out; the server stops the zone 2 minutes later
    "failed": "idle",        # can be resumed; the error is shown as an attribute
    "stopped": "idle",
}


def zone_view(zone: Mapping[str, Any], base_url: str) -> ZoneView:
    session = zone.get("session") or {}
    raw = zone.get("state") or session.get("state") or "stopped"
    src = session.get("source") or {}
    np = src.get("now_playing") or {}
    stype = src.get("type")
    if stype == "radio":
        source = np.get("title")
    elif stype == "library":
        source = LIBRARY_SOURCE
    elif stype == "spotify":
        source = "Spotify"
    elif stype == "airplay":
        source = "AirPlay"
    else:
        source = None
    vol = zone.get("volume")
    zone_id = int(zone.get("id", zone.get("zone_id")))
    return ZoneView(
        zone_id=zone_id,
        name=zone.get("name") or f"Zone {zone_id}",
        state=_STATE_MAP.get(raw, "idle"),
        raw_state=raw,
        source_type=stype,
        source=source,
        volume_level=None if vol is None else max(0.0, min(1.0, float(vol) / 100)),
        now_playing=NowPlaying(
            title=np.get("title"),
            artist=np.get("artist"),
            album=np.get("album"),
            image_url=absolute_url(base_url, np.get("art")),
            duration=np.get("duration"),
            position=np.get("elapsed"),
            track_id=np.get("track_id"),
            album_id=np.get("album_id"),
            station_id=np.get("station_id"),
        ),
        error=session.get("error"),
        members=tuple(zone.get("member_names") or zone.get("members") or ()),
        member_serials=tuple(zone.get("members") or ()),
        echo=bool(zone.get("echo")),
    )


def merge_zone_state(zone: Mapping[str, Any] | None, event: Mapping[str, Any]) -> dict[str, Any]:
    """Apply a `zone_state` SSE event to the zone dict from GET /api/zones.

    The event carries zone_id/name/members/volume/session/state but not the REST-only fields
    (member_names, saved, default), so those are kept from what we had.
    """
    out = dict(zone or {})
    out.update({k: v for k, v in event.items() if k not in ("type", "ts", "zone_id")})
    out["id"] = event["zone_id"]
    return out


# --------------------------------------------------------------------------- SSE
@dataclass(frozen=True)
class ServerEvent:
    event: str
    data: dict[str, Any]


async def iter_sse(lines: AsyncIterable[bytes]) -> AsyncIterator[ServerEvent]:
    """Parse a text/event-stream. Comments (': ping') and retry hints are skipped."""
    name = "message"
    data: list[str] = []
    async for raw in lines:
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        if not line:
            if data:
                payload = "\n".join(data)
                try:
                    parsed = json.loads(payload)
                except ValueError:
                    parsed = {"raw": payload}
                yield ServerEvent(name, parsed if isinstance(parsed, dict) else {"value": parsed})
            name, data = "message", []
            continue
        if line.startswith(":"):
            continue
        key, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if key == "event":
            name = value
        elif key == "data":
            data.append(value)


# --------------------------------------------------------------------------- client
class OpenHouseClient:
    """Thin async wrapper over the Open House REST API."""

    def __init__(self, session: aiohttp.ClientSession, base_url: str, token: str | None = None) -> None:
        self._session = session
        self.base_url = normalise_url(base_url)
        self._token = token or None

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"} if self._token else {}

    def url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    async def _request(self, method: str, path: str, *, json_body: Any = None,
                       params: Mapping[str, Any] | None = None) -> Any:
        try:
            async with self._session.request(method, self.url(path), json=json_body, params=params,
                                             headers=self._headers, timeout=REQUEST_TIMEOUT) as resp:
                if resp.status in (401, 403):
                    raise OpenHouseAuthError(f"{resp.status} from {path}")
                if resp.status >= 400:
                    raise OpenHouseError(await _detail(resp))
                if resp.content_type != "application/json":
                    raise OpenHouseConnectionError(f"{path} answered {resp.content_type}, not JSON")
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            why = str(err) or ("no answer in 15 s" if isinstance(err, TimeoutError) else type(err).__name__)
            raise OpenHouseConnectionError(f"{method} {path}: {why}") from err

    async def _get(self, path: str, **params: Any) -> Any:
        return await self._request("GET", path, params=params or None)

    async def _post(self, path: str, body: Any = None) -> Any:
        return await self._request("POST", path, json_body=body if body is not None else {})

    # ---- reads
    async def meta(self) -> dict[str, Any]:
        data = await self._get("/api/v1/meta")
        if not isinstance(data, dict) or data.get("app") != "openhouse":
            raise OpenHouseConnectionError("that server isn't Open House")
        return data

    async def zones(self) -> list[dict[str, Any]]:
        """Saved zones. Ad-hoc 'Play to…' zones are left out unless ?all=true, which we don't use."""
        return await self._get("/api/zones")

    async def radio(self) -> list[dict[str, Any]]:
        return await self._get("/api/radio")

    async def playlists(self) -> list[dict[str, Any]]:
        return await self._get("/api/playlists")

    async def playlist(self, playlist_id: int) -> dict[str, Any]:
        return await self._get(f"/api/playlists/{playlist_id}")

    async def library_stats(self) -> dict[str, Any]:
        return await self._get("/api/library/stats")

    async def artists(self, letter: str | None = None, offset: int = 0, limit: int = 500) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"offset": offset, "limit": limit}
        if letter:
            params["letter"] = letter
        return await self._get("/api/library/artists", **params)

    async def artist(self, artist_id: int) -> dict[str, Any]:
        return await self._get(f"/api/library/artists/{artist_id}")

    async def albums(self, offset: int = 0, limit: int = 100, sort: str = "artist") -> list[dict[str, Any]]:
        return await self._get("/api/library/albums", offset=offset, limit=limit, sort=sort)

    async def album(self, album_id: int) -> dict[str, Any]:
        return await self._get(f"/api/library/albums/{album_id}")

    async def fetch_image(self, url: str) -> tuple[bytes | None, str | None]:
        """Art for the media browser (HA proxies it, so an http LAN URL works on an https dashboard)."""
        try:
            async with self._session.get(url, headers=self._headers, timeout=REQUEST_TIMEOUT) as resp:
                if resp.status != 200:
                    return None, None
                return await resp.read(), resp.content_type
        except (aiohttp.ClientError, TimeoutError):
            return None, None

    # ---- zone commands
    async def play(self, zone_id: int, spec: Mapping[str, Any]) -> dict[str, Any]:
        return await self._post(f"/api/zones/{zone_id}/play", dict(spec))

    async def resume(self, zone_id: int) -> dict[str, Any]:
        return await self._post(f"/api/zones/{zone_id}/resume")

    async def pause(self, zone_id: int) -> dict[str, Any]:
        return await self._post(f"/api/zones/{zone_id}/pause")

    async def stop(self, zone_id: int) -> dict[str, Any]:
        return await self._post(f"/api/zones/{zone_id}/stop")

    async def next(self, zone_id: int) -> dict[str, Any]:
        return await self._post(f"/api/zones/{zone_id}/next")

    async def previous(self, zone_id: int) -> dict[str, Any]:
        return await self._post(f"/api/zones/{zone_id}/previous")

    async def set_volume(self, zone_id: int, level: int) -> dict[str, Any]:
        return await self._post(f"/api/zones/{zone_id}/volume", {"level": max(0, min(100, int(level)))})

    # ---- live events
    async def events(self) -> AsyncIterator[ServerEvent]:
        """Yield events from GET /api/events until the connection ends. The caller reconnects."""
        try:
            async with self._session.get(self.url("/api/events"), headers={**self._headers,
                                         "Accept": "text/event-stream"}, timeout=SSE_TIMEOUT) as resp:
                if resp.status in (401, 403):
                    raise OpenHouseAuthError(f"{resp.status} from /api/events")
                if resp.status >= 400:
                    raise OpenHouseConnectionError(f"/api/events answered {resp.status}")
                async for ev in iter_sse(resp.content):
                    yield ev
        except (aiohttp.ClientError, TimeoutError, asyncio.IncompleteReadError) as err:
            raise OpenHouseConnectionError(f"event stream: {err or type(err).__name__}") from err


async def _detail(resp: aiohttp.ClientResponse) -> str:
    try:
        body = await resp.json(content_type=None)
    except (ValueError, aiohttp.ClientError):
        return f"HTTP {resp.status}"
    if isinstance(body, dict) and body.get("detail"):
        return str(body["detail"])
    return f"HTTP {resp.status}"
