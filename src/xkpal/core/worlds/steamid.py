"""Works out which player ID a Steam account has on a server.

Palworld makes the ID from the 17 digits of the Steam account, with Google's CityHash64. Only the part for texts of 33 to
64 bytes is needed, because the digits always take 34. The steps are Google's: https://github.com/google/cityhash (MIT).
"""

from __future__ import annotations

import re

_STEAM = re.compile(r"7656119\d{10}")
_ALL = (1 << 64) - 1
_K2 = 0x9AE16A3B2F90404F


def _turn(intValue: int, intBits: int) -> int:
    """Moves the bits in a circle."""
    return (intValue >> intBits | intValue << 64 - intBits) & _ALL


def _flip(intValue: int) -> int:
    """Turns the order of the bytes around."""
    return int.from_bytes((intValue & _ALL).to_bytes(8, "little"), "big")


def _city_hash(bytText: bytes) -> int:
    """CityHash64 for 33 to 64 bytes."""
    intSize = len(bytText)
    if not 33 <= intSize <= 64:
        raise ValueError("Only texts of 33 to 64 bytes.")

    def word(intAt: int) -> int:
        """Eight bytes as a number. A place below zero counts from the end."""
        intStart = intAt if intAt >= 0 else intSize + intAt
        return int.from_bytes(bytText[intStart : intStart + 8], "little")

    # The letters are the ones in Google's own code, so both can be read side by side.
    intMul = _K2 + intSize * 2 & _ALL
    intA, intB, intC, intD = word(0) * _K2 & _ALL, word(8), word(-24), word(-32)
    intE, intF, intG, intH = word(16) * _K2 & _ALL, word(24) * 9 & _ALL, word(-8), word(-16) * intMul & _ALL
    intU = _turn(intA + intG & _ALL, 43) + (_turn(intB, 30) + intC) * 9 & _ALL
    intV = ((intA + intG & _ALL) ^ intD) + intF + 1 & _ALL
    intW = _flip((intU + intV) * intMul) + intH & _ALL
    intX = _turn(intE + intF & _ALL, 42) + intC & _ALL
    intY = (_flip((intV + intW) * intMul) + intG) * intMul & _ALL
    intZ = intE + intF + intC & _ALL
    intA = _flip((intX + intZ) * intMul + intY) + intB & _ALL
    intB = (intZ + intA) * intMul + intD + intH & _ALL
    intB = (intB ^ intB >> 47) * intMul & _ALL
    return intB + intX & _ALL


def steam_id(strText: str) -> str:
    """Finds a Steam ID in what somebody typed or pasted, such as a link to a profile. Empty if there is none."""
    objFound = _STEAM.search(strText)
    return objFound.group() if objFound else ""


def player_id(strSteamId: str) -> str:
    """The ID this Steam account has on every server."""
    if not _STEAM.fullmatch(strSteamId):
        raise ValueError("A Steam ID has 17 digits and starts with 7656119.")
    intHash = _city_hash(strSteamId.encode("utf-16-le"))
    return f"{(intHash & 0xFFFFFFFF) + (intHash >> 32) * 23 & 0xFFFFFFFF:08X}" + "0" * 24
