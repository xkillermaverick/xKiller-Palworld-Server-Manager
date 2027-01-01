"""Signs something with the secret key of the app's makers (Ed25519, RFC 8032). The app itself can only check.

It is written out like ``core/signature.py``, so that it also works with the Python of a finished program, which has no
library for it on every system. The secret is the text of a .pem file in ``UPDATE_SIGNER``. GitHub has it, and nobody else.
"""

from __future__ import annotations

import base64
import hashlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from xkpal.core import signature

WHERE = "UPDATE_SIGNER"


def _bytes_of(tupPoint: signature.Point) -> bytes:
    """The 32 bytes that stand for a point."""
    intTurned = pow(tupPoint[2], -1, signature._PRIME)
    intX, intY = tupPoint[0] * intTurned % signature._PRIME, tupPoint[1] * intTurned % signature._PRIME
    return (intY | (intX & 1) << 255).to_bytes(32, "little")


def _number(*bytParts: bytes) -> int:
    """A number made of some bytes, as the method asks for it."""
    return int.from_bytes(hashlib.sha512(b"".join(bytParts)).digest(), "little")


def sign(bytText: bytes, strPem: str = "") -> tuple[bytes, bytes]:
    """The signature for a text, and the public half of the key. Both are empty without a secret."""
    strPem = (strPem or os.environ.get(WHERE, "")).strip()
    if not strPem:
        return b"", b""
    bytKey = base64.b64decode("".join(strLine for strLine in strPem.splitlines() if "-----" not in strLine))
    # A key of this kind is a few fixed bytes that name the method, and then its 32 secret ones.
    if len(bytKey) != 48 or bytKey[:16] != bytes.fromhex("302e020100300506032b657004220420"):
        raise SystemExit(f"{WHERE} does not hold a key for Ed25519.")
    bytWide = hashlib.sha512(bytKey[16:]).digest()
    intSecret = int.from_bytes(bytWide[:32], "little") & (2**254 - 8) | 2**254
    assert signature._START is not None
    bytPublic = _bytes_of(signature._times(intSecret, signature._START))
    intOnce = _number(bytWide[32:], bytText) % signature._ORDER
    bytFirst = _bytes_of(signature._times(intOnce, signature._START))
    intSecond = (intOnce + _number(bytFirst, bytPublic, bytText) * intSecret) % signature._ORDER
    return bytFirst + intSecond.to_bytes(32, "little"), bytPublic
