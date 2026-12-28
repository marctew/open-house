"""The only module that imports alexapy.

A thin async wrapper over the calls the spike proved, so the bridge logic above it can be
unit-tested against a fake (tests/fakes.py). Everything here is unofficial Amazon app API.
"""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Protocol

log = logging.getLogger("openhouse.alexa.client")

WHA_TYPE = "A3C9PE6TNYLTCH"   # deviceType of multi-room music groups


class AlexaError(RuntimeError):
    """A private-API call failed or returned something we didn't expect."""


class AlexaLoginRequired(AlexaError):
    pass


class AlexaClientProto(Protocol):
    connected: bool

    async def connect(self) -> None: ...
    async def close(self) -> None: ...
    async def devices(self) -> list[dict]: ...
    async def music_groups(self) -> list[dict]: ...
    async def room_groups(self) -> list[dict]: ...
    async def update_room_group(self, group_id: str, changes: dict) -> bool: ...
    async def create_music_group(self, name: str, members: list[dict], space_id: str) -> dict | None: ...
    async def delete_music_group(self, group_id: str) -> bool: ...
    async def text_command(self, device: dict, text: str) -> None: ...
    async def stop(self, device: dict) -> None: ...
    async def set_volume(self, device: dict, level: int) -> None: ...


def slim_device(d: dict) -> dict:
    # Capabilities can't tell a multi-room Echo from the old 2nd-gen Dot (identical lists), so
    # multiroom_capable is decided in discovery: member of any music group (F15).
    return {
        "serial": d.get("serialNumber"),
        "name": d.get("accountName"),
        "family": d.get("deviceFamily"),
        "type": d.get("deviceType"),
        "online": bool(d.get("online")),
        "locale": d.get("locale") or "en-GB",
        "members": d.get("clusterMembers") or [],
    }


CALL_TIMEOUT = 15.0     # seconds for any one Amazon call


class AlexaClient:
    """Real client. One long-lived AlexaLogin; cookies persist in <alexa_dir>/.storage (F14)."""

    RELOGIN_MIN_INTERVAL = 600  # don't hammer Amazon's login (F14)

    def __init__(self, settings) -> None:
        self.s = settings
        self.login = None
        self.connected = False
        self.last_login_attempt = 0.0
        self.last_error: str | None = None
        self._login_lock = asyncio.Lock()
        self._groups_answer: str | None = None      # what Amazon said when it wouldn't list the groups; asked once
        # Amazon call health over the last hour, for the status page / HA
        self.stats: dict = {"calls": 0, "slow": 0, "timeouts": 0, "throttled": 0, "last_problem": None,
                            "window_start": time.time()}

    def _stat(self, key: str, what: str | None = None) -> None:
        st = self.stats
        if time.time() - st["window_start"] > 3600:
            st.update(calls=0, slow=0, timeouts=0, throttled=0, window_start=time.time())
        st[key] += 1
        if what:
            st["last_problem"] = {"at": time.time(), "what": what, "kind": key}

    # ---- session ---------------------------------------------------------
    async def connect(self) -> None:
        from alexapy import AlexaLogin  # local import: keeps alexapy out of tests

        async with self._login_lock:
            if self.connected:
                return
            now = time.time()
            if now - self.last_login_attempt < self.RELOGIN_MIN_INTERVAL and self.login is not None:
                raise AlexaLoginRequired("login attempted recently; waiting before retrying")
            self.last_login_attempt = now
            store: Path = self.s.alexa_dir
            (store / ".storage").mkdir(mode=0o700, parents=True, exist_ok=True)
            if self.login is None:
                self.login = AlexaLogin(
                    url=self.s.amazon_domain,
                    email=self.s.amazon_email,
                    password=self.s.amazon_password,
                    outputpath=lambda name: str(store / name),
                    otp_secret=self.s.amazon_otp_secret,
                )
            login = self.login
            cookies = await login.load_cookie()
            if cookies and await login.test_loggedin(cookies):
                log.info("alexa: reused saved cookies")
            else:
                log.info("alexa: logging in to %s", self.s.amazon_domain)
                await login.login(cookies=cookies)
                for _ in range(3):
                    if login.status.get("login_successful"):
                        break
                    await login.login(data=login.status)
                if not login.status.get("login_successful"):
                    keys = [k for k, v in login.status.items() if v]
                    self.last_error = f"login failed ({', '.join(keys)})"
                    raise AlexaLoginRequired(self.last_error)
            await login.save_cookiefile()
            if self.s.alexa_api_base:
                login._alexa_api_url = self.s.alexa_api_base  # F14 workaround
            self.connected = True
            self.last_error = None

    async def close(self) -> None:
        if self.login is not None:
            try:
                await self.login.close()
            except Exception:
                pass
        self.connected = False

    async def _call(self, what: str, coro_fn, *args, **kw):
        """Run one alexapy call; map its errors, drop the session on login errors."""
        from alexapy.errors import AlexapyLoginError, AlexapyTooManyRequestsError

        if not self.connected:
            await self.connect()
        t0 = time.monotonic()
        try:
            # alexapy backs off and retries on Amazon throttling, which can hang a call for minutes
            return await asyncio.wait_for(coro_fn(*args, **kw), CALL_TIMEOUT)
        except asyncio.TimeoutError:
            self._stat("timeouts", what)
            raise AlexaError(f"{what}: no answer from Amazon in {CALL_TIMEOUT:.0f}s") from None
        except AlexapyLoginError as e:
            self.connected = False
            self.last_error = f"{what}: login expired"
            raise AlexaLoginRequired(self.last_error) from e
        except AlexapyTooManyRequestsError as e:
            self._stat("throttled", what)
            raise AlexaError(f"{what}: rate limited by Amazon") from e
        except AlexaError:
            raise
        except Exception as e:
            raise AlexaError(f"{what}: {e!r}") from e
        finally:
            took = time.monotonic() - t0
            self._stat("calls")
            if took > 3:
                self._stat("slow", what)
                log.warning("alexa %s took %.1fs", what, took)

    async def _ready(self) -> None:
        """Connect before arguments that capture self.login are built (it is None until then)."""
        if not self.connected:
            await self.connect()

    def _api(self, d: dict):
        from alexapy import AlexaAPI

        shim = SimpleNamespace(  # AlexaAPI only reads these attributes
            device_serial_number=d["serial"], _device_type=d["type"],
            _device_family=d.get("family"), _locale=d.get("locale") or "en-GB",
            _cluster_members=d.get("members") or [],
        )
        return AlexaAPI(shim, self.login)

    # ---- reads -----------------------------------------------------------
    async def devices(self) -> list[dict]:
        from alexapy import AlexaAPI

        await self._ready()
        raw = await self._call("get_devices", AlexaAPI.get_devices, self.login)
        if raw is None:
            raise AlexaError("get_devices returned nothing")
        return [slim_device(d) for d in raw]

    async def music_groups(self) -> list[dict]:
        from alexapy import AlexaAPI

        await self._ready()
        raw = await self._call("get_multiroom_music_groups", AlexaAPI.get_multiroom_music_groups, self.login)
        if raw is None:
            raise AlexaError(f"get_multiroom_music_groups returned nothing ({await self._why_no_groups()})")
        return [{"serial": g.get("id"), "name": g.get("name"),
                 "members": sorted(m.get("dsn") for m in g.get("members") or []),
                 "member_types": {m.get("dsn"): m.get("deviceType") for m in g.get("members") or []},
                 "category": g.get("mrmCategory")} for g in raw]

    async def _why_no_groups(self) -> str:
        """alexapy only says None. Ask once more and say what came back: the status and the shape, never the contents."""
        from alexapy import AlexaAPI

        if self._groups_answer is None:
            try:
                r = await self._call("groups check", AlexaAPI._multiroom_group_request, "get", self.login,
                                     "/api/wholeHomeAudio/v1/groups")
                if r is None:
                    self._groups_answer = "refused"
                else:
                    self._groups_answer = f"HTTP {r.status} {r.content_type}"
                    if "json" in (r.content_type or ""):
                        body = await r.json(content_type=None)
                        self._groups_answer += ", " + (", ".join(f"{k}: {type(v).__name__}" for k, v in list(body.items())[:5])
                                                       if isinstance(body, dict) else type(body).__name__)
            except AlexaLoginRequired:
                raise
            except Exception as e:
                self._groups_answer = type(e).__name__
        return self._groups_answer

    async def room_groups(self) -> list[dict]:
        from alexapy import AlexaAPI

        await self._ready()
        raw = await self._call("get_appliance_groups", AlexaAPI.get_appliance_groups, self.login)
        if raw is None:
            raise AlexaError("get_appliance_groups returned nothing")
        return raw

    # ---- writes ----------------------------------------------------------
    async def update_room_group(self, group_id: str, changes: dict) -> bool:
        from alexapy import AlexaAPI

        await self._ready()
        return bool(await self._call("update_appliance_group", AlexaAPI._update_appliance_group,
                                     self.login, group_id, changes))

    async def create_music_group(self, name: str, members: list[dict], space_id: str) -> dict | None:
        from alexapy import AlexaAPI

        await self._ready()
        g = await self._call("create_multiroom_music_group", AlexaAPI.create_multiroom_music_group,
                             self.login, name, members, space_id=space_id)
        if not g:
            return None
        return {"serial": g.get("id"), "name": g.get("name"),
                "members": sorted(m.get("dsn") for m in g.get("members") or [])}

    async def delete_music_group(self, group_id: str) -> bool:
        from alexapy import AlexaAPI

        await self._ready()
        return bool(await self._call("delete_multiroom_music_group",
                                     AlexaAPI.delete_multiroom_music_group, self.login, group_id))

    async def text_command(self, device: dict, text: str) -> None:
        await self._ready()
        await self._call("run_custom", self._api(device).run_custom, text, queue_delay=0)

    async def stop(self, device: dict) -> None:
        await self._ready()
        await self._call("stop", self._api(device).stop, queue_delay=0)

    async def set_volume(self, device: dict, level: int) -> None:
        await self._ready()
        await self._call("set_volume", self._api(device).set_volume, max(0, min(100, level)) / 100,
                         queue_delay=0)

    async def set_volumes(self, devices: list[dict], level: int | list[int]) -> None:
        """Set several Echos in ONE Amazon request (a parallel behavior), not one call per Echo.
        `level` is one volume for them all, or a list with one for each."""
        levels = level if isinstance(level, list) else [level] * len(devices)
        if len(devices) == 1:
            return await self.set_volume(devices[0], levels[0])
        await self._ready()
        nodes = [{
            "@type": "com.amazon.alexa.behaviors.model.OpaquePayloadOperationNode",
            "type": "Alexa.DeviceControls.Volume",
            "operationPayload": {
                "deviceType": d["type"],
                "deviceSerialNumber": d["serial"],
                "locale": d.get("locale") or "en-GB",
                "customerId": self.login.customer_id,
                "value": max(0, min(100, lv)),
            },
        } for d, lv in zip(devices, levels, strict=True)]
        parallel = {"@type": "com.amazon.alexa.behaviors.model.ParallelNode", "nodesToExecute": nodes}
        await self._call("set_volume", self._api(devices[0]).run_behavior, parallel, queue_delay=0)
