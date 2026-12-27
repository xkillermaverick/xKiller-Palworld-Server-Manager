"""Tells from the words on a mod's page whether it is meant for a server.

No website has a field for this, so it is a careful guess. When the page does not say it clearly, the app
says exactly that and lets people decide.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from enum import StrEnum


class Fit(StrEnum):
    """What a page says about servers, in the words people see."""

    SERVER = "Made for servers too"
    PLAYER = "For each player's own PC"
    OTHER = "Not a mod for the game"
    UNKNOWN = "Its page does not mention servers"


_DEDICATED = r"(?:dedicated|server)"
# Checked first, because such a page often also says that the mod works while playing on a server.
_ONLY_PLAYERS = re.compile(
    r"client[- ]?side(?:d)? (?:only|mod)|only client[- ]?side|completely client[- ]?side|mod is\s+client[- ]?side"
    r"|clients? only|do(?:es)? ?n[o']t (?:try to |need to )?(?:be )?install\w* (?:this(?: mod)? |it )?(?:on|in) (?:your |a |the )?"
    + _DEDICATED
    + r"|(?:should|must) not be installed on (?:your |a |the )?"
    + _DEDICATED
    + r"|servers? do(?:es)? not need|not work on (?:\w+ ){0,2}servers?",
    re.IGNORECASE,
)
_SERVERS = re.compile(
    r"dedicated servers?|works? on (?:a |the )?(?:dedicated|community servers?)|for servers?\b|server[- ]?side"
    r"|install(?:ed|ation|s|ing)? (?:\w+ ){0,4}(?:on|in|for) (?:your |a |the )?(?:dedicated |windows |linux )?servers?"
    r"|palserver[\\/ -]|instructions for server|both (?:the )?client and (?:the )?server",
    re.IGNORECASE,
)
_NO_MODS = frozenset(("saved games", "reshade", "character preset", "ini tweak", "tutorials for players"))
_LOOKS = frozenset(("user interface", "music", "sound fx", "visual effects/particles", "camera", "hair", "face"))


def judge(strText: str, itrTags: Iterable[str] = ()) -> Fit:
    """Weighs the words on a page and its tags."""
    setTags = {strTag.lower() for strTag in itrTags}
    if setTags & _NO_MODS:
        return Fit.OTHER
    if _ONLY_PLAYERS.search(strText):
        return Fit.PLAYER
    if _SERVERS.search(strText):
        return Fit.SERVER
    return Fit.PLAYER if setTags & _LOOKS else Fit.UNKNOWN
