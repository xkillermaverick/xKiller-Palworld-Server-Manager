"""Certificates from Let's Encrypt for the web servers that cannot get one by themselves.

It follows RFC 8555. This computer proves that the name leads to it by showing a small file on port 80. The key of the
certificate is made here and never leaves this computer.
"""

from __future__ import annotations

import base64
import contextlib
import datetime
import hashlib
import importlib.util
import json
import logging
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ... import APP_NAME, __version__
from ..files import write_atomic
from ..tasks import Task
from .words import refused

if TYPE_CHECKING:
    from cryptography import x509
    from cryptography.hazmat.primitives.asymmetric import ec

logApp = logging.getLogger(__name__)

OFFICE = "https://acme-v02.api.letsencrypt.org/directory"
PROOF = ".well-known/acme-challenge"
_PATIENCE = 90.0  # Seconds the office has to look at the file.
_LARGEST = 1024 * 1024


class NoCertificate(RuntimeError):
    """The office did not give one, in words the user can read."""


def possible() -> bool:
    """Says if this computer has the package for it. Macs with an Intel processor do not."""
    return importlib.util.find_spec("cryptography") is not None


def files(pthFolder: Path, strName: str) -> tuple[Path, Path]:
    """Where the certificate of a name and its key are."""
    return pthFolder / strName / "chain.pem", pthFolder / strName / "key.pem"


def _read(pthFolder: Path, strName: str) -> x509.Certificate | None:
    """The certificate that is here, as long as it belongs to its key."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    pthChain, pthKey = files(pthFolder, strName)
    with contextlib.suppress(OSError, ValueError, TypeError):
        objHave = x509.load_pem_x509_certificate(pthChain.read_bytes())
        objKey = serialization.load_pem_private_key(pthKey.read_bytes(), None)
        if objHave.public_key() == objKey.public_key():
            return objHave
    return None


def due(pthFolder: Path, strName: str) -> bool:
    """Says if a new one is needed: there is none yet, or two thirds of its time are over."""
    objHave = _read(pthFolder, strName)
    if objHave is None or objHave.issuer == objHave.subject:
        return True
    dtmFrom, dtmUntil = objHave.not_valid_before_utc, objHave.not_valid_after_utc
    return datetime.datetime.now(datetime.UTC) > dtmUntil - (dtmUntil - dtmFrom) / 3


def stand_in(pthFolder: Path, strName: str) -> None:
    """Makes one that no browser trusts, because a web server does not even start without. The real one replaces it."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    if _read(pthFolder, strName) is not None:
        return
    objKey, dtmNow = ec.generate_private_key(ec.SECP256R1()), datetime.datetime.now(datetime.UTC)
    objWho = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Waiting for the certificate")])
    objNew = (
        x509.CertificateBuilder()
        .subject_name(objWho)
        .issuer_name(objWho)
        .public_key(objKey.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(dtmNow - datetime.timedelta(days=1))
        .not_valid_after(dtmNow + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(strName)]), critical=False)
        .sign(objKey, hashes.SHA256())
    )
    _keep(pthFolder, strName, objKey, _pem(objNew))


def _pem(objOne: x509.Certificate) -> bytes:
    """A certificate as text."""
    from cryptography.hazmat.primitives import serialization

    return objOne.public_bytes(serialization.Encoding.PEM)


def _secret(objKey: ec.EllipticCurvePrivateKey) -> bytes:
    """A key as text."""
    from cryptography.hazmat.primitives import serialization

    return objKey.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _keep(pthFolder: Path, strName: str, objKey: ec.EllipticCurvePrivateKey, bytChain: bytes) -> None:
    """Saves both files. When only one of them made it, they do not fit, and a new certificate is asked for."""
    pthChain, pthKey = files(pthFolder, strName)
    pthChain.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(pthKey, _secret(objKey), blnPrivate=True)
    write_atomic(pthChain, bytChain)


def _b64(bytRaw: bytes) -> str:
    """The way the office wants bytes."""
    return base64.urlsafe_b64encode(bytRaw).rstrip(b"=").decode("ascii")


class _Office:
    """The conversation with the certificate office. Every message is signed with this computer's own key."""

    def __init__(self, pthKey: Path, strOffice: str, objTrust: ssl.SSLContext | None) -> None:
        """Learns where everything is, and signs up when this computer is new there."""
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        self._objTrust, self._strOnce, self._strWho = objTrust, "", ""
        try:
            varKey = serialization.load_pem_private_key(pthKey.read_bytes(), None)
        except (OSError, ValueError, TypeError):
            varKey = None
        if not isinstance(varKey, ec.EllipticCurvePrivateKey):
            varKey = ec.generate_private_key(ec.SECP256R1())
            pthKey.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(pthKey, _secret(varKey), blnPrivate=True)
        self._objKey = varKey
        objPoint = varKey.public_key().public_numbers()
        self._dicKey = {
            "crv": "P-256",
            "kty": "EC",
            "x": _b64(objPoint.x.to_bytes(32, "big")),
            "y": _b64(objPoint.y.to_bytes(32, "big")),
        }
        self.dicPlaces = json.loads(self._send(strOffice)[1])
        dicHead, _bytBody = self.ask(self.dicPlaces["newAccount"], {"termsOfServiceAgreed": True})
        self._strWho = dicHead["location"]

    @property
    def mark(self) -> str:
        """What stands behind the dot in every proof."""
        strKey = json.dumps(self._dicKey, separators=(",", ":"), sort_keys=True)
        return _b64(hashlib.sha256(strKey.encode()).digest())

    def _send(self, strUrl: str, bytBody: bytes | None = None, *, strWay: str = "") -> tuple[dict[str, str], bytes]:
        """One question and its answer."""
        if not strUrl.startswith("https://"):
            raise NoCertificate(refused(""))
        objAsk = urllib.request.Request(
            strUrl,
            bytBody,
            {"Content-Type": "application/jose+json", "User-Agent": f"{APP_NAME}/{__version__}"},
            method=strWay or ("POST" if bytBody is not None else "GET"),
        )
        with urllib.request.urlopen(objAsk, timeout=30, context=self._objTrust) as objAnswer:
            dicHead = {strOne.lower(): strTwo for strOne, strTwo in objAnswer.headers.items()}
            self._strOnce = dicHead.get("replay-nonce", self._strOnce)
            return dicHead, objAnswer.read(_LARGEST)

    def ask(self, strUrl: str, varBody: Any) -> tuple[dict[str, str], bytes]:
        """Sends one signed message. ``None`` only asks for something."""
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec, utils

        for _intTry in range(8):
            if not self._strOnce:
                self._send(self.dicPlaces["newNonce"], strWay="HEAD")
            dicFirst = {"alg": "ES256", "nonce": self._strOnce, "url": strUrl}
            dicFirst |= {"kid": self._strWho} if self._strWho else {"jwk": self._dicKey}
            strFirst = _b64(json.dumps(dicFirst).encode())
            strBody = "" if varBody is None else _b64(json.dumps(varBody).encode())
            intR, intS = utils.decode_dss_signature(
                self._objKey.sign(f"{strFirst}.{strBody}".encode(), ec.ECDSA(hashes.SHA256()))
            )
            dicWhole = {
                "protected": strFirst,
                "payload": strBody,
                "signature": _b64(intR.to_bytes(32, "big") + intS.to_bytes(32, "big")),
            }
            self._strOnce = ""
            try:
                return self._send(strUrl, json.dumps(dicWhole).encode())
            except urllib.error.HTTPError as excError:
                strWhy = excError.read(_LARGEST).decode("utf-8", "replace")
                self._strOnce = excError.headers.get("Replay-Nonce") or ""
                # A number that is too old. The office wants the same message with a new one.
                if "badNonce" not in strWhy:
                    logApp.warning("The certificate office refused: %s", strWhy[:500])
                    raise NoCertificate(refused(strWhy)) from excError
                logApp.info("The certificate office wants a new number: %s", strWhy[:300])
        raise NoCertificate(refused(""))

    def wait(self, strUrl: str, setDone: set[str], objTask: Task) -> dict[str, Any]:
        """Asks again and again until something is done."""
        dblEnd = time.monotonic() + _PATIENCE
        while time.monotonic() < dblEnd:
            dicNow = json.loads(self.ask(strUrl, None)[1])
            if dicNow.get("status") in setDone:
                return dicNow
            if dicNow.get("status") == "invalid":
                logApp.warning("The certificate office could not check: %s", str(dicNow)[:800])
                raise NoCertificate(refused(json.dumps(dicNow)))
            objTask.sleep(2)
        raise NoCertificate("Let's Encrypt takes too long. The app tries again later.")


def obtain(
    pthFolder: Path,
    strName: str,
    pthProof: Path,
    objTask: Task,
    *,
    strOffice: str = OFFICE,
    objTrust: ssl.SSLContext | None = None,
) -> None:
    """Gets a new certificate. The web server has to show what is in ``pthProof`` on port 80 already."""
    try:
        _obtain(_Office(pthFolder / "account.pem", strOffice, objTrust), pthFolder, strName, pthProof, objTask)
    except (OSError, ValueError, KeyError, TypeError) as excError:
        logApp.warning("No certificate for %s: %s", strName, excError)
        raise NoCertificate("Let's Encrypt cannot be reached. The app tries again later.") from excError


def _obtain(objOffice: _Office, pthFolder: Path, strName: str, pthProof: Path, objTask: Task) -> None:
    """The steps in order: ask for it, prove the name, hand in the public key, and save what comes back."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    objTask.update(f"Getting a certificate for {strName}")
    dicHead, bytOrder = objOffice.ask(objOffice.dicPlaces["newOrder"], {"identifiers": [{"type": "dns", "value": strName}]})
    strOrder, dicOrder = dicHead["location"], json.loads(bytOrder)
    for strCheck in dicOrder["authorizations"]:
        dicCheck = json.loads(objOffice.ask(strCheck, None)[1])
        if dicCheck["status"] == "valid":
            continue
        dicWay = next(dicOne for dicOne in dicCheck["challenges"] if dicOne["type"] == "http-01")
        strToken = str(dicWay["token"])
        # It becomes the name of a file, so nothing else may be in it.
        if not strToken.replace("-", "").replace("_", "").isalnum():
            raise NoCertificate(refused(""))
        pthFile = pthProof / PROOF / strToken
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        pthFile.write_text(f"{strToken}.{objOffice.mark}", encoding="ascii")
        try:
            objOffice.ask(dicWay["url"], {})
            objOffice.wait(strCheck, {"valid"}, objTask)
        finally:
            pthFile.unlink(missing_ok=True)
    objKey = ec.generate_private_key(ec.SECP256R1())
    objWish = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(x509.Name([]))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(strName)]), critical=False)
        .sign(objKey, hashes.SHA256())
    )
    objOffice.wait(strOrder, {"ready"}, objTask)
    objOffice.ask(dicOrder["finalize"], {"csr": _b64(objWish.public_bytes(serialization.Encoding.DER))})
    bytChain = objOffice.ask(objOffice.wait(strOrder, {"valid"}, objTask)["certificate"], None)[1]
    if x509.load_pem_x509_certificate(bytChain).public_key() != objKey.public_key():
        raise NoCertificate(refused(""))
    _keep(pthFolder, strName, objKey, bytChain)
    logApp.info("A new certificate for %s", strName)
