from __future__ import annotations

import base64
import datetime as dt
import json
import time

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from cryptography.x509.verification import Store

from openhouse.skill.verify import VerificationError, Verifier, check_cert_url

URL = "https://s3.amazonaws.com/echo.api/echo-api-cert-12.pem"
SKILL = "amzn1.ask.skill.test"


def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make_chain(san="echo-api.amazon.com", days=30):
    now = dt.datetime.now(dt.timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca = (x509.CertificateBuilder().subject_name(_name("Test Root")).issuer_name(_name("Test Root"))
          .public_key(ca_key.public_key()).serial_number(1).not_valid_before(now - dt.timedelta(days=1))
          .not_valid_after(now + dt.timedelta(days=365))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
          .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                       content_commitment=False, key_encipherment=False, data_encipherment=False,
                                       key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
          .sign(ca_key, hashes.SHA256()))
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf = (x509.CertificateBuilder().subject_name(_name(san)).issuer_name(ca.subject)
            .public_key(key.public_key()).serial_number(2).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=days))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(san)]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    pem = leaf.public_bytes(serialization.Encoding.PEM)
    return Store([ca]), pem, key


def body(ts=None, app=SKILL):
    ts = ts or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return json.dumps({"version": "1.0", "context": {"System": {"application": {"applicationId": app}}},
                       "request": {"type": "LaunchRequest", "timestamp": ts}}).encode()


def sign(key, raw):
    return base64.b64encode(key.sign(raw, padding.PKCS1v15(), hashes.SHA256())).decode()


def verifier(store, pem):
    async def fetch(url):
        return pem
    return Verifier(SKILL, store=store, fetch=fetch)


async def test_valid_request_passes():
    store, pem, key = make_chain()
    raw = body()
    await verifier(store, pem).verify({"signaturecertchainurl": URL, "signature-256": sign(key, raw)}, raw,
                                      json.loads(raw))


async def test_tampered_body_fails():
    store, pem, key = make_chain()
    raw = body()
    with pytest.raises(VerificationError, match="signature"):
        await verifier(store, pem).verify({"signaturecertchainurl": URL, "signature-256": sign(key, raw)},
                                          raw + b" ", json.loads(raw))


async def test_wrong_san_fails():
    store, pem, key = make_chain(san="evil.example.com")
    raw = body()
    with pytest.raises(VerificationError, match="chain"):
        await verifier(store, pem).verify({"signaturecertchainurl": URL, "signature-256": sign(key, raw)}, raw,
                                          json.loads(raw))


async def test_untrusted_root_fails():
    _, pem, key = make_chain()
    other_store, _, _ = make_chain()
    raw = body()
    with pytest.raises(VerificationError, match="chain"):
        await verifier(other_store, pem).verify({"signaturecertchainurl": URL, "signature-256": sign(key, raw)},
                                                raw, json.loads(raw))


async def test_old_timestamp_fails():
    store, pem, key = make_chain()
    old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
    raw = body(ts=old)
    with pytest.raises(VerificationError, match="timestamp"):
        await verifier(store, pem).verify({"signaturecertchainurl": URL, "signature-256": sign(key, raw)}, raw,
                                          json.loads(raw))


async def test_wrong_app_fails():
    store, pem, key = make_chain()
    raw = body(app="amzn1.ask.skill.other")
    with pytest.raises(VerificationError, match="applicationId"):
        await verifier(store, pem).verify({"signaturecertchainurl": URL, "signature-256": sign(key, raw)}, raw,
                                          json.loads(raw))


@pytest.mark.parametrize("url", [
    "http://s3.amazonaws.com/echo.api/echo-api-cert.pem",
    "https://notamazon.com/echo.api/echo-api-cert.pem",
    "https://s3.amazonaws.com/EcHo.aPi/echo-api-cert.pem",
    "https://s3.amazonaws.com/invalid.path/echo-api-cert.pem",
    "https://s3.amazonaws.com:563/echo.api/echo-api-cert.pem",
    "https://s3.amazonaws.com/echo.api/../invalid.path/echo-api-cert.pem",
])
def test_bad_cert_urls(url):
    with pytest.raises(VerificationError):
        check_cert_url(url)


@pytest.mark.parametrize("url", [
    "https://s3.amazonaws.com/echo.api/echo-api-cert.pem",
    "https://s3.amazonaws.com:443/echo.api/echo-api-cert.pem",
    "https://s3.amazonaws.com/echo.api/../echo.api/echo-api-cert.pem",
    "HTTPS://s3.AmazonAWS.com/echo.api/echo-api-cert.pem",
])
def test_good_cert_urls(url):
    check_cert_url(url)
