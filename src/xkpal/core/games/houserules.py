"""Everything a host can choose about the players of a server: the rules, how the rank counts, and what the app says.

The app and the control panel both draw their forms from this one list, so neither has a rule that the other lacks.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from .. import minds, persona
from ..settings import GameServerSettings
from ..settings.limits import LIMITS

TELL, WARN, KICK, BAN = "tell", "warn", "kick", "ban"
MANNERS = ((TELL, "Only tell me"), (WARN, "Warn"), (KICK, "Warn, then kick"))
ANSWERS = (("command", "Only to commands"), ("name", "When called by name"), ("always", "Natural talk"))
_THERE = ("on", "As chosen there")
PLAYERS, RANKS, MESSAGES, ASSISTANT = "Players", "Ranks", "Messages in the game", "Assistant"
# What the app does on its own. The window has it under Details.
CARE = "By itself"


@dataclass(frozen=True, slots=True)
class Rule:
    """One thing to choose. The name is that of the setting."""

    strName: str
    strTitle: str
    strGroup: str
    strHelp: str = ""
    strUnit: str = ""
    # What stands there instead of 0.
    strZero: str = ""
    tupChoices: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Saying:
    """Something the app says in the game. Empty means the usual words, and where there are none, nothing is said."""

    strId: str
    strTitle: str
    strUsual: str
    # What can stand in it besides what every sentence can have. The usual words show all of it.
    strMore: str = ""


RULES = (
    Rule("intGrace", "Time after a warning", PLAYERS, "With 0 somebody is removed at once.", "seconds"),
    Rule("intPing", "Highest ping", PLAYERS, "For games that tell it.", "ms", "Any"),
    Rule("intPingSeconds", "Measured over", PLAYERS, "A bad moment does not count.", "seconds"),
    Rule("strPingThen", "If it stays higher", PLAYERS, tupChoices=MANNERS),
    Rule("strPingWhen", "The ping matters", PLAYERS, tupChoices=(("", "Always"), ("full", "When the server is full"))),
    Rule("intIdle", "Idle for", PLAYERS, "So long without a point while others make some.", "minutes", "Never"),
    Rule("strIdleThen", "If somebody stands idle", PLAYERS, tupChoices=MANNERS),
    Rule("intUneven", "Largest difference between teams", PLAYERS, "", "players", "Any"),
    Rule("strUnevenThen", "If somebody makes it larger", PLAYERS, tupChoices=MANNERS),
    Rule(
        "strVotes",
        "Players vote",
        PLAYERS,
        "With !votekick and !skip, in games that tell their chat. At least three have to play.",
        tupChoices=(
            ("", "About nothing"),
            ("kick", "About removing somebody"),
            ("map", "About the next map"),
            ("all", "About both"),
        ),
    ),
    Rule("intVotePart", "Votes that are needed", PLAYERS, "Of everybody who plays.", "%"),
    Rule(
        "strBans",
        "A ban counts",
        PLAYERS,
        "For games that take a ban by name.",
        tupChoices=(("", "Only here"), ("all", "On all my servers of this game")),
    ),
    Rule("intRankLow", "Lowest rank", RANKS, "", "", "Any"),
    Rule("intRankHigh", "Highest rank", RANKS, "", "", "Any"),
    Rule(
        "strRankThen",
        "If somebody has another rank",
        RANKS,
        "A ban ends by itself when the rank fits again.",
        tupChoices=(*MANNERS, (BAN, "Warn, then ban")),
    ),
    Rule("intNewRounds", "Rounds for new players", RANKS, "So long the lowest rank does not count for them.", "", "None"),
    Rule(
        "strNewBegin",
        "New players begin",
        RANKS,
        "What the game or their account tells is only a guess until they played.",
        tupChoices=(("known", "With a guess"), ("", "At rank 1")),
    ),
    Rule("intWinWorth", "A win is worth", RANKS, "Against somebody with the same rank.", "MMR"),
    Rule("intLossPart", "A loss costs", RANKS, "Of what a win is worth. Low ranks lose less.", "%"),
    Rule("intRankPlayers", "Players for a round that counts", RANKS),
    Rule("intRankSeconds", "Time in a round that counts", RANKS, "", "seconds"),
    Rule(
        "strAssistant",
        "When it answers",
        ASSISTANT,
        "It has to be on under Bots and commands.",
        tupChoices=(_THERE, *ANSWERS, ("", "Never")),
    ),
    Rule(
        "strMind",
        "Who answers first",
        ASSISTANT,
        "Only one that you added there.",
        tupChoices=(_THERE, *minds.NAMES.items()),
    ),
    Rule("strMask", "Personality", ASSISTANT, tupChoices=(_THERE, *persona.MASKS)),
    *(
        Rule(strName, strTitle, ASSISTANT, strHelp, tupChoices=(_THERE, *persona.WHO))
        for strName, strTitle, strHelp in persona.MAY
    ),
)
CARES = (
    Rule("intSleep", "Sleep when empty", CARE, "It wakes up when somebody wants to join.", "minutes", "Never"),
    Rule(
        "strNewVersion",
        "If a new version comes",
        CARE,
        "Steam is asked every hour while the server runs.",
        tupChoices=(
            ("", "Nothing"),
            ("tell", "Only tell me"),
            ("empty", "Update when nobody plays"),
            ("always", "Update after a warning"),
        ),
    ),
)
SAYINGS = (
    Saying("welcome", "Welcome", ""),
    Saying("rank", "Another rank", "{name}, your rank is {rank}. This server is for ranks {low} to {high}."),
    Saying("ping", "High ping", "{name}, your ping is {ping}. At most {most} is allowed here.", "{ping} {limit}"),
    Saying("idle", "Standing idle", "{name}, are you there? No points for {count}.", "{time}"),
    Saying("team", "Uneven teams", "{name}, please go back. The teams are uneven now."),
    Saying("level", "New level", "{name} reached level {level}"),
    Saying("risen", "New rank", "{name} reached rank {rank}"),
    Saying(
        "votekick",
        "A vote about somebody",
        "{name} wants to remove {who}. Type !yes to agree. Votes needed: {votes}.",
        "{who} {votes}",
    ),
    Saying(
        "voteskip",
        "A vote about the map",
        "{name} wants the next map. Type !yes to agree. Votes needed: {votes}.",
        "{votes}",
    ),
    Saying("asked", "Answer to !rank", "{name}: rank {rank}, MMR {xp}"),
)
# What every sentence can have.
EVERYWHERE = "{player} {rank} {mmr} {level} {ingame} {hours} {low} {high} {server} {game} {map} {players} {most} {address}"
# The gaps in the usual words have other names, because other sentences with the same words share their translation.
_AS_TYPED = {"name": "player", "xp": "mmr", "count": "time"}
LONGEST = 200


def usual(objSaying: Saying, strWords: str) -> str:
    """The usual words with the names of the gaps that people type. ``strWords`` is the sentence in their language."""
    dicNames = _AS_TYPED | ({"most": "limit"} if objSaying.strId == "ping" else {})
    return re.sub(r"\{(\w+)\}", lambda mchGap: "{" + dicNames.get(mchGap[1], mchGap[1]) + "}", strWords)


def fill(strWords: str, dicIs: Mapping[str, object]) -> str:
    """Puts what is known into the gaps. What nobody knows stays as it was typed."""
    return re.sub(r"\{(\w+)\}", lambda mchGap: str(dicIs.get(mchGap[1].casefold(), mchGap[0])), strWords)


def limits(strName: str) -> tuple[int, int]:
    """Between which numbers a setting may be."""
    dblLow, dblHigh = LIMITS[(GameServerSettings, strName)]
    return int(dblLow), int(dblHigh)


def change(objOwn: GameServerSettings, dicNew: Mapping[str, object]) -> bool:
    """Takes over what somebody chose, by the names of the settings and ``say.`` with the name of a sentence.

    Whatever does not fit is left out. Says if anything changed.
    """
    blnDone = False
    for objRule in (*CARES, *RULES):
        varIs = dicNew.get(objRule.strName)
        if varIs is None:
            continue
        if objRule.tupChoices:
            varNew: object = varIs if varIs in [strIs for strIs, _strWords in objRule.tupChoices] else None
        else:
            intLow, intHigh = limits(objRule.strName)
            strIs = str(varIs).strip()
            varNew = min(max(int(strIs), intLow), intHigh) if re.fullmatch(r"\d{1,6}", strIs) else None
        if varNew is not None and varNew != getattr(objOwn, objRule.strName):
            setattr(objOwn, objRule.strName, varNew)
            blnDone = True
    for objSaying in SAYINGS:
        varIs = dicNew.get(f"say.{objSaying.strId}")
        if isinstance(varIs, str) and varIs.strip()[:LONGEST] != objOwn.dicSayings.get(objSaying.strId, ""):
            objOwn.dicSayings[objSaying.strId] = " ".join(varIs.split())[:LONGEST]
            blnDone = True
    return blnDone
