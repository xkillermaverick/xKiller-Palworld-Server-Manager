"""The certificate that makes the connection to the control panel private.

Without one from a certificate office, the app signs its own. The connection is just as private then, but a browser
cannot know who made it and asks once. The page in the app shows the fingerprint to compare.
"""

from __future__ import annotations

import datetime
import hashlib
import ipaddress
import logging
import re
import shutil
import ssl
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from ..files import read_json, write_atomic, write_json
from ..layout import WINDOWS

logApp = logging.getLogger(__name__)

# Phones and browsers refuse certificates that are good for longer.
DAYS = 390
RENEW_DAYS = 30


class CertificateError(RuntimeError):
    """There is no certificate that can be used, in words for the user."""


def _alternatives(lstNames: Sequence[str]) -> tuple[list[str], list[str]]:
    """Splits what the site is called into names and numbers. Both have to be in the certificate."""
    lstWords, lstNumbers = [], []
    for strName in lstNames:
        try:
            lstNumbers.append(str(ipaddress.ip_address(strName)))
        except ValueError:
            if re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?", strName):
                lstWords.append(strName.lower())
    return lstWords, lstNumbers


def _make(pthCertificate: Path, pthKey: Path, lstNames: Sequence[str]) -> None:
    """Signs a new certificate with the package for it."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    lstWords, lstNumbers = _alternatives(lstNames)
    objKey = ec.generate_private_key(ec.SECP256R1())
    objName = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Palworld control panel")])
    dtmNow = datetime.datetime.now(datetime.UTC)
    objCertificate = (
        x509.CertificateBuilder()
        .subject_name(objName)
        .issuer_name(objName)
        .public_key(objKey.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(dtmNow - datetime.timedelta(days=1))
        .not_valid_after(dtmNow + datetime.timedelta(days=DAYS))
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    *(x509.DNSName(strWord) for strWord in lstWords),
                    *(x509.IPAddress(ipaddress.ip_address(strNumber)) for strNumber in lstNumbers),
                ]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(objKey, hashes.SHA256())
    )
    write_atomic(
        pthKey,
        objKey.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
        blnPrivate=True,
    )
    write_atomic(pthCertificate, objCertificate.public_bytes(serialization.Encoding.PEM))


def _make_with_openssl(pthCertificate: Path, pthKey: Path, lstNames: Sequence[str]) -> None:
    """The same with OpenSSL, which every Mac has. The package for it does not exist for Macs with Intel processors."""
    strTool = shutil.which("openssl")
    if strTool is None:
        raise CertificateError("OpenSSL is needed to make a certificate. Install it, or choose a certificate of your own.")
    lstWords, lstNumbers = _alternatives(lstNames)
    strNames = ",".join([*(f"DNS:{strWord}" for strWord in lstWords), *(f"IP:{strNumber}" for strNumber in lstNumbers)])
    with tempfile.TemporaryDirectory() as strFolder:
        pthOptions, pthNewKey, pthNew = (Path(strFolder) / strName for strName in ("options.cnf", "key.pem", "new.pem"))
        pthOptions.write_text(
            "[req]\ndistinguished_name=who\nx509_extensions=more\nprompt=no\n[who]\nCN=Palworld control panel\n"
            f"[more]\nsubjectAltName={strNames}\nbasicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n",
            encoding="ascii",
        )
        lstCommand = [strTool, "req", "-x509", "-newkey", "rsa:2048", "-sha256", "-nodes", "-days", str(DAYS)]
        lstCommand += ["-config", str(pthOptions), "-keyout", str(pthNewKey), "-out", str(pthNew)]
        intHidden = subprocess.CREATE_NO_WINDOW if WINDOWS else 0
        objResult = subprocess.run(
            lstCommand, capture_output=True, text=True, errors="replace", timeout=60, check=False, creationflags=intHidden
        )
        if objResult.returncode != 0:
            raise CertificateError(f"OpenSSL could not make a certificate: {objResult.stderr.strip()[-200:]}")
        write_atomic(pthKey, pthNewKey.read_bytes(), blnPrivate=True)
        write_atomic(pthCertificate, pthNew.read_bytes())


def ours(pthFolder: Path, lstNames: Sequence[str]) -> tuple[Path, Path]:
    """The app's own certificate and its key. A new one is made when the old one ends soon or misses a name."""
    pthCertificate, pthKey, pthAbout = (pthFolder / strName for strName in ("site.pem", "site.key", "site.json"))
    dblNow = datetime.datetime.now(datetime.UTC).timestamp()
    varAbout = read_json(pthAbout)
    dicAbout = varAbout if isinstance(varAbout, dict) else {}
    blnFresh = dblNow < float(dicAbout.get("ends") or 0) - RENEW_DAYS * 86400
    blnNamed = set(lstNames) <= set(dicAbout.get("names") or [])
    if blnFresh and blnNamed and pthCertificate.is_file() and pthKey.is_file():
        return pthCertificate, pthKey
    # Names from before are kept, so a certificate that was accepted is not replaced each time an address comes and goes.
    lstAll = list(dict.fromkeys([*lstNames, *(dicAbout.get("names") or [])]))[:40]
    pthFolder.mkdir(parents=True, exist_ok=True)
    try:
        _make(pthCertificate, pthKey, lstAll)
    except ImportError:
        _make_with_openssl(pthCertificate, pthKey, lstAll)
    write_json(pthAbout, {"names": lstAll, "ends": dblNow + DAYS * 86400})
    return pthCertificate, pthKey


def context(pthCertificate: Path, pthKey: Path) -> ssl.SSLContext:
    """What the site needs to answer in private."""
    objContext = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    objContext.minimum_version = ssl.TLSVersion.TLSv1_2
    objContext.set_alpn_protocols(["http/1.1"])
    try:
        # A key with a password would make the app wait for somebody to type it, so an empty one is given.
        objContext.load_cert_chain(pthCertificate, pthKey, password=lambda: "")
    except (OSError, ssl.SSLError) as excError:
        raise CertificateError(
            "The certificate cannot be used. It has to be a PEM file, with its key in a second file without a password."
        ) from excError
    return objContext


def fingerprint(pthCertificate: Path) -> str:
    """The number a browser shows for this certificate, to compare."""
    mchFound = re.search(
        r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",
        pthCertificate.read_text(encoding="ascii", errors="replace"),
        re.DOTALL,
    )
    if mchFound is None:
        return ""
    strHash = hashlib.sha256(ssl.PEM_cert_to_DER_cert(mchFound.group())).hexdigest().upper()
    return ":".join(strHash[intAt : intAt + 2] for intAt in range(0, len(strHash), 2))
