"""Checks a signature: whether a text was signed by the one owner of a secret key, and not changed since.

The method is Ed25519 (RFC 8032). Only checking is done here, with the public half of the key, so nothing in this file is
secret and nothing here can make a signature. It is written out because the library for it does not exist on every Mac the
app runs on. A test compares it with that library and with the examples of the RFC.
"""

from __future__ import annotations

import hashlib

_PRIME = 2**255 - 19
_ORDER = 2**252 + 27742317777372353535851937790883648493
_CURVE = -121665 * pow(121666, -1, _PRIME) % _PRIME
_ROOT = pow(2, (_PRIME - 1) // 4, _PRIME)  # A square root of minus one.

# A point as x, y, z and t, where the real place is x/z and y/z. That saves a slow division at every step.
type Point = tuple[int, int, int, int]


def _add(tupOne: Point, tupTwo: Point) -> Point:
    """Adds two points of the curve."""
    intA = (tupOne[1] - tupOne[0]) * (tupTwo[1] - tupTwo[0]) % _PRIME
    intB = (tupOne[1] + tupOne[0]) * (tupTwo[1] + tupTwo[0]) % _PRIME
    intC = 2 * tupOne[3] * tupTwo[3] * _CURVE % _PRIME
    intD = 2 * tupOne[2] * tupTwo[2] % _PRIME
    intE, intF, intG, intH = intB - intA, intD - intC, intD + intC, intB + intA
    return intE * intF % _PRIME, intG * intH % _PRIME, intF * intG % _PRIME, intE * intH % _PRIME


def _times(intTimes: int, tupPoint: Point) -> Point:
    """Adds a point to itself many times."""
    tupSum: Point = (0, 1, 1, 0)
    while intTimes > 0:
        if intTimes & 1:
            tupSum = _add(tupSum, tupPoint)
        tupPoint = _add(tupPoint, tupPoint)
        intTimes >>= 1
    return tupSum


def _point(bytPlace: bytes) -> Point | None:
    """Reads a point. None when there is no such point on the curve."""
    intY = int.from_bytes(bytPlace, "little")
    intSide, intY = intY >> 255, intY & (2**255 - 1)
    if intY >= _PRIME:
        return None
    intSquare = (intY * intY - 1) * pow(_CURVE * intY * intY + 1, -1, _PRIME) % _PRIME
    if not intSquare:
        return None if intSide else (0, intY, 1, 0)
    intX = pow(intSquare, (_PRIME + 3) // 8, _PRIME)
    if (intX * intX - intSquare) % _PRIME:
        intX = intX * _ROOT % _PRIME
    if (intX * intX - intSquare) % _PRIME:
        return None
    if intX & 1 != intSide:
        intX = _PRIME - intX
    return intX, intY, 1, intX * intY % _PRIME


_START = _point((4 * pow(5, -1, _PRIME) % _PRIME).to_bytes(32, "little"))


def signed_by(bytPublic: bytes, bytText: bytes, bytSignature: bytes) -> bool:
    """Says if the owner of this public key signed exactly this text."""
    if len(bytPublic) != 32 or len(bytSignature) != 64 or _START is None:
        return False
    tupOwner, tupFirst = _point(bytPublic), _point(bytSignature[:32])
    intSecond = int.from_bytes(bytSignature[32:], "little")
    if tupOwner is None or tupFirst is None or intSecond >= _ORDER:
        return False
    intHash = int.from_bytes(hashlib.sha512(bytSignature[:32] + bytPublic + bytText).digest(), "little") % _ORDER
    tupLeft, tupRight = _times(intSecond, _START), _add(tupFirst, _times(intHash, tupOwner))
    return not (
        (tupLeft[0] * tupRight[2] - tupRight[0] * tupLeft[2]) % _PRIME
        or (tupLeft[1] * tupRight[2] - tupRight[1] * tupLeft[2]) % _PRIME
    )
