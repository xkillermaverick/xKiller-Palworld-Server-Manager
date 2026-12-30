"""Pals as a file: to keep them, to give them to somebody, or to bring them into another world.

The file says in plain words what a Pal is, and nothing about whose it was or in which world. Bringing one in makes a new
Pal like it, with the same checks as every other change. So a file cannot do more than somebody with the editor.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from xkpal.core.worlds.beings import Details
from xkpal.core.worlds.savefile import SaveError

_SORT, _VERSION = "Palworld Pals", 1
_KEPT = (
    *("kind", "name", "gender", "level", "stars", "talents", "souls", "passives", "moves", "trust"),
    *("alpha", "lucky", "awake", "work"),
)
# A whole Palbox, and what it takes on the disk at most.
MOST, _MOST_BYTES = 960, 4_000_000


def content(itrPals: Iterable[Details]) -> dict[str, Any]:
    """What goes into the file."""
    return {
        "sort": _SORT,
        "version": _VERSION,
        "pals": [{strName: dicPal[strName] for strName in _KEPT if dicPal[strName] != ""} for dicPal in itrPals],
    }


def pals_in(varContent: Any) -> list[Details]:
    """The Pals of such a file, as somebody would wish for them in the editor."""
    varPals = varContent.get("pals") if isinstance(varContent, dict) and varContent.get("sort") == _SORT else None
    if not isinstance(varPals, list) or not varPals or not all(isinstance(varPal, dict) for varPal in varPals):
        raise SaveError("There are no Pals in this file.")
    if varContent.get("version") != _VERSION:
        raise SaveError("This file is from a newer version of the app.")
    if len(varPals) > MOST:
        raise SaveError(f"A file has at most {MOST} Pals.")
    if any("kind" not in dicPal or not dicPal.keys() <= set(_KEPT) for dicPal in varPals):
        raise SaveError("There are no Pals in this file.")
    return varPals


def read(pthFile: Path) -> list[Details]:
    """Opens a file somebody chose."""
    try:
        if pthFile.stat().st_size > _MOST_BYTES:
            raise SaveError("There are no Pals in this file.")
        return pals_in(json.loads(pthFile.read_text(encoding="utf-8-sig")))
    except (ValueError, RecursionError) as excWhy:
        raise SaveError("There are no Pals in this file.") from excWhy
