"""Why a server of another game ended, in plain words, out of the last lines of its log."""

from __future__ import annotations

import re
from collections.abc import Iterable

from ..layout import WINDOWS

# What a log says, and what that means for somebody who never read one. The first that fits counts, so what is certain
# stands before what is only likely.
_SAYS = (
    (r"No space left on device|There is not enough space on the disk", "The disk is full."),
    (
        r"OutOfMemoryError|std::bad_alloc|Cannot allocate memory|Could not reserve enough space|insufficient memory",
        "It ran out of memory.",
    ),
    (r"UnsupportedClassVersionError|requires (?:running the server with )?Java \d+", "It needs another version of Java."),
    (r"GLIBC(?:XX)?_[\d.]+'? not found", "It needs a newer version of Linux."),
    (
        r"error while loading shared libraries|cannot open shared object file",
        "It needs a library that this computer does not have.",
    ),
    (r"(?:VCRUNTIME|MSVCP)\d+", "It needs the Microsoft Visual C++ Redistributable."),
    (r"Invalid or corrupt jarfile|SteamAPI_Init.*missing", "Its program is damaged. Press Update now."),
    (
        r"Address already in use|Failed to bind|Couldn't bind|bind\(\) failed|EADDRINUSE"
        r"|Only one usage of each socket address",
        "Another program uses one of its ports.",
    ),
    (
        r"ModLoadingException|Missing or unsupported mandatory dependencies|Incompatible mods? (?:found|set)"
        r"|ModResolutionException|Mod resolution|MissingModsException|Could not load (?:file or assembly|mod)",
        "A mod does not fit. Turn off the one that came last.",
    ),
    (
        r"Exception (?:loading|reading) .{0,40}(?:world|level|region)|Failed to (?:load|read) (?:the )?(?:world|save|level)"
        r"|Unexpected end of ZLIB|(?:world|save) (?:file )?is corrupt",
        "Its world may be damaged. Restore a backup if it does not start again.",
    ),
    (r"Permission denied|Access (?:to the path .{0,200} )?is denied|EACCES", "It may not read or write one of its files."),
)
_PATTERNS = tuple((re.compile(strHow, re.IGNORECASE), strWhy) for strHow, strWhy in _SAYS)
# What the system itself says with the number a program ends with.
_CODES = (
    {3221225781: "It needs the Microsoft Visual C++ Redistributable.", 3221225495: "It ran out of memory."}
    if WINDOWS
    else {-9: "The system ended it. Often that means that memory ran out."}
)


def why(lstLines: Iterable[str], intCode: int | None) -> str:
    """The reason, or nothing when nobody can tell."""
    strAll = "\n".join(lstLines)
    strSaid = next((strWhy for rgxHow, strWhy in _PATTERNS if rgxHow.search(strAll)), "")
    return strSaid or _CODES.get((intCode or 0) & 0xFFFFFFFF if WINDOWS else intCode or 0, "")
