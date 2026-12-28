"""Settings, read once from the environment (and .env).

Everything secret lives in .env, outside git. Defaults match the LXC 447 deployment.
"""
from __future__ import annotations

import os
import socket
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


def _bool(v: str | None, default: bool) -> bool:
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _list(v: str | None) -> list[str]:
    return [x.strip() for x in (v or "").split(",") if x.strip()]


@dataclass
class Settings:
    # paths
    data_dir: Path = Path("data")
    music_root: Path = Path("/mnt/unraid/Media/Music")

    # web
    host: str = "0.0.0.0"
    port: int = 8790
    public_base_url: str = "https://openhouse.marctew.com"
    api_token: str = ""                  # needed off the LAN; LAN is open
    trusted_networks: list[str] = field(default_factory=list)  # extra CIDRs counted as LAN
    tunnel_peer: str = "192.168.4.122"   # the Cloudflare tunnel's connector: whatever comes from it is from outside
    design_state: Path | None = None     # the design updater's state_dir; default DATA_DIR/design

    # alexa
    alexa_enabled: bool = True
    amazon_domain: str = "amazon.co.uk"
    amazon_email: str = ""
    amazon_password: str = ""
    amazon_otp_secret: str = ""
    alexa_api_base: str = "https://eu-api-alexa.amazon.com"   # F14 alexapy UK-host workaround
    trigger_device: str = "Gaming Room Echo"   # name or serial; must be multi-room capable (F15)
    trigger_phrase: str = "open house stream"  # text command sent to the trigger Echo
    trigger_mode: str = "fixed"                # fixed (always the trigger Echo) | member (an Echo in the zone)
    trigger_restore: str = "on_stop"           # on_stop | after_launch | never  (Phase 0 #1)
    zone_ready_secs: int = 30                  # F6: new music groups need ~5-30 s
    launch_timeout_secs: float = 12.0
    zone_gc_days: int = 30

    # skill
    skill_id: str = ""                   # amzn1.ask.skill.…; empty = don't check (dev only)
    skill_verify: bool = True            # full Alexa request verification (4.2)

    # stream
    output_format: str = "mp3"           # mp3 (320k) | aac (256k)
    crossfade_secs: float = 0.0
    watchdog_grace_secs: float = 3.0

    # mqtt
    mqtt_host: str = ""                  # empty = MQTT off
    mqtt_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""
    mqtt_prefix: str = "openhouse"
    mqtt_discovery_prefix: str = "homeassistant"

    # spotify / airplay
    librespot_bin: str = "librespot"
    shairport_bin: str = "shairport-sync"
    shairport2_bin: str = "/opt/shairport-ap2/bin/shairport-sync"   # built --with-airplay-2 (needs nqptp)
    airplay_version: str = "auto"      # auto (2 if shairport2_bin exists), 1 or 2
    pause_stop_mins: str = "15"        # stop a zone left paused this long; 0 = never
    spotify_enabled: bool = False
    airplay_enabled: bool = False
    spotify_bitrate: int = 320

    @property
    def db_path(self) -> Path:
        return self.data_dir / "openhouse.db"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def alexa_dir(self) -> Path:
        return self.data_dir / "alexa"

    @property
    def art_cache(self) -> Path:
        return self.data_dir / "art"

    @property
    def design_dir(self) -> Path:
        return self.design_state or self.data_dir / "design"

    def lan_base_url(self) -> str:
        """This server's address as the rest of the house sees it (HOST is usually 0.0.0.0, which is no address)."""
        host = self.host
        if host in ("0.0.0.0", "::", ""):
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.connect((self.mqtt_host or "192.0.2.1", 9))      # sends nothing: only asks which way out
                    host = s.getsockname()[0]
            except OSError:
                host = socket.gethostname()
        return f"http://{host}:{self.port}"

    @property
    def local_base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"


def load(env_file: str | os.PathLike | None = None) -> Settings:
    load_dotenv(env_file or os.environ.get("OPENHOUSE_ENV", ".env"))
    e = os.environ.get
    s = Settings(
        data_dir=Path(e("DATA_DIR", "data")),
        music_root=Path(e("MUSIC_ROOT", "/mnt/unraid/Media/Music")),
        host=e("HOST", "0.0.0.0"),
        port=int(e("PORT", "8790")),
        public_base_url=e("PUBLIC_BASE_URL", "https://openhouse.marctew.com").rstrip("/"),
        api_token=e("API_TOKEN", ""),
        trusted_networks=_list(e("TRUSTED_NETWORKS")),
        tunnel_peer=e("OPENHOUSE_TUNNEL_PEER", "192.168.4.122").strip(),
        design_state=Path(e("OPENHOUSE_DESIGN_STATE")) if e("OPENHOUSE_DESIGN_STATE") else None,
        alexa_enabled=_bool(e("ALEXA_ENABLED"), True),
        amazon_domain=e("AMAZON_DOMAIN", "amazon.co.uk"),
        amazon_email=e("AMAZON_EMAIL", ""),
        amazon_password=e("AMAZON_PASSWORD", ""),
        amazon_otp_secret=e("AMAZON_OTP_SECRET", "").replace(" ", ""),
        alexa_api_base=e("ALEXA_API_BASE", "https://eu-api-alexa.amazon.com"),
        trigger_device=e("TRIGGER_DEVICE", "Gaming Room Echo"),
        trigger_phrase=e("TRIGGER_PHRASE", "open house stream"),
        trigger_restore=e("TRIGGER_RESTORE", "on_stop"),
        trigger_mode=e("TRIGGER_MODE", "fixed"),
        zone_ready_secs=int(e("ZONE_READY_SECS", "30")),
        launch_timeout_secs=float(e("LAUNCH_TIMEOUT_SECS", "12")),
        zone_gc_days=int(e("ZONE_GC_DAYS", "30")),
        skill_id=e("SKILL_ID", ""),
        skill_verify=_bool(e("SKILL_VERIFY"), True),
        output_format=e("OUTPUT_FORMAT", "mp3"),
        crossfade_secs=float(e("CROSSFADE_SECS", "0")),
        watchdog_grace_secs=float(e("WATCHDOG_GRACE_SECS", "3")),
        mqtt_host=e("MQTT_HOST", ""),
        mqtt_port=int(e("MQTT_PORT", "1883")),
        mqtt_username=e("MQTT_USERNAME", ""),
        mqtt_password=e("MQTT_PASSWORD", ""),
        mqtt_prefix=e("MQTT_PREFIX", "openhouse"),
        mqtt_discovery_prefix=e("MQTT_DISCOVERY_PREFIX", "homeassistant"),
        librespot_bin=e("LIBRESPOT_BIN", "librespot"),
        shairport_bin=e("SHAIRPORT_BIN", "shairport-sync"),
        shairport2_bin=e("SHAIRPORT2_BIN", "/opt/shairport-ap2/bin/shairport-sync"),
        airplay_version=e("AIRPLAY_VERSION", "auto"),
        pause_stop_mins=e("PAUSE_STOP_MINS", "15"),
        spotify_enabled=_bool(e("SPOTIFY_ENABLED"), False),
        airplay_enabled=_bool(e("AIRPLAY_ENABLED"), False),
        spotify_bitrate=int(e("SPOTIFY_BITRATE", "320")),
    )
    if s.trigger_restore not in ("on_stop", "after_launch", "never"):
        raise ValueError("TRIGGER_RESTORE must be on_stop, after_launch or never")
    if s.airplay_version not in ("auto", "1", "2"):
        raise ValueError("AIRPLAY_VERSION must be auto, 1 or 2")
    if s.trigger_mode not in ("fixed", "member"):
        raise ValueError("TRIGGER_MODE must be fixed or member")
    if s.output_format not in ("mp3", "aac"):
        raise ValueError("OUTPUT_FORMAT must be mp3 or aac")
    for d in (s.data_dir, s.log_dir, s.alexa_dir, s.art_cache):
        d.mkdir(parents=True, exist_ok=True)
    return s
