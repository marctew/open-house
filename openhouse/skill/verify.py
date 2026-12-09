"""Alexa request verification for a self-hosted HTTPS skill endpoint (spec 4.2).

Amazon's rules:
  1. SignatureCertChainUrl: https, host s3.amazonaws.com, path under /echo.api/, port 443 if given.
  2. The chain is valid now, chains to a trusted root, and the leaf's SAN includes echo-api.amazon.com.
  3. The Signature-256 header is a base64 RSA-SHA256 signature of the raw body by the leaf key.
  4. request.timestamp is within 150 s of now.
Plus our own check: the applicationId is our skill.
"""
from __future__ import annotations

import base64
import datetime as dt
import logging
import posixpath
import time
from typing import Awaitable, Callable
from urllib.parse import urlparse

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

log = logging.getLogger("openhouse.skill.verify")

ECHO_SAN = "echo-api.amazon.com"
MAX_SKEW = 150


class VerificationError(Exception):
    pass


def check_cert_url(url: str) -> None:
    if not url:
        raise VerificationError("no SignatureCertChainUrl")
    u = urlparse(url)
    if (u.scheme or "").lower() != "https":
        raise VerificationError("cert url not https")
    if (u.hostname or "").lower() != "s3.amazonaws.com":
        raise VerificationError("cert url host not s3.amazonaws.com")
    if u.port not in (None, 443):
        raise VerificationError("cert url port not 443")
    if not posixpath.normpath(u.path).startswith("/echo.api/"):
        raise VerificationError("cert url path not under /echo.api/")


def _default_store():
    import certifi
    from cryptography.x509.verification import Store

    import warnings

    with open(certifi.where(), "rb") as f, warnings.catch_warnings():
        warnings.simplefilter("ignore")   # one old root in certifi has a non-positive serial
        return Store(x509.load_pem_x509_certificates(f.read()))


async def _default_fetch(url: str) -> bytes:
    import httpx

    async with httpx.AsyncClient(timeout=5) as c:
        r = await c.get(url)
        r.raise_for_status()
        return r.content


class Verifier:
    def __init__(self, skill_id: str = "", store=None,
                 fetch: Callable[[str], Awaitable[bytes]] | None = None,
                 now: Callable[[], float] | None = None) -> None:
        self.skill_id = skill_id
        self._store = store
        self._fetch = fetch or _default_fetch
        self._now = now or time.time
        self._cache: dict[str, tuple[float, x509.Certificate]] = {}

    @property
    def store(self):
        if self._store is None:
            self._store = _default_store()
        return self._store

    async def leaf_for(self, url: str) -> x509.Certificate:
        check_cert_url(url)
        hit = self._cache.get(url)
        if hit and hit[0] > self._now():
            return hit[1]
        pem = await self._fetch(url)
        certs = x509.load_pem_x509_certificates(pem)
        if not certs:
            raise VerificationError("empty cert chain")
        leaf, inter = certs[0], certs[1:]
        from cryptography.x509 import DNSName
        from cryptography.x509.verification import PolicyBuilder, VerificationError as VErr

        when = dt.datetime.fromtimestamp(self._now(), dt.timezone.utc)
        try:
            verifier = PolicyBuilder().store(self.store).time(when).build_server_verifier(DNSName(ECHO_SAN))
            verifier.verify(leaf, inter)
        except VErr as e:
            raise VerificationError(f"cert chain invalid: {e}") from e
        # cache until the leaf expires (max 1 h, so a revoked/rotated cert is picked up)
        exp = leaf.not_valid_after_utc.timestamp()
        self._cache[url] = (min(exp, self._now() + 3600), leaf)
        return leaf

    async def verify(self, headers, body: bytes, req: dict) -> None:
        url = headers.get("signaturecertchainurl", "")
        sig256 = headers.get("signature-256")
        sig1 = headers.get("signature")
        if not (sig256 or sig1):
            raise VerificationError("no signature header")
        leaf = await self.leaf_for(url)
        try:
            if sig256:
                leaf.public_key().verify(base64.b64decode(sig256), body, padding.PKCS1v15(), hashes.SHA256())
            else:
                leaf.public_key().verify(base64.b64decode(sig1), body, padding.PKCS1v15(), hashes.SHA1())
        except (InvalidSignature, ValueError) as e:
            raise VerificationError("bad signature") from e
        check_timestamp(req, self._now())
        check_app_id(req, self.skill_id)


def check_timestamp(req: dict, now: float) -> None:
    ts = (req.get("request") or {}).get("timestamp")
    if not ts:
        raise VerificationError("no timestamp")
    try:
        when = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError as e:
        raise VerificationError("bad timestamp") from e
    if abs(now - when) > MAX_SKEW:
        raise VerificationError("timestamp too old")


def app_id_of(req: dict) -> str | None:
    ctx = ((req.get("context") or {}).get("System") or {}).get("application") or {}
    ses = (req.get("session") or {}).get("application") or {}
    return ctx.get("applicationId") or ses.get("applicationId")


def check_app_id(req: dict, skill_id: str) -> None:
    if skill_id and app_id_of(req) != skill_id:
        raise VerificationError("wrong applicationId")
