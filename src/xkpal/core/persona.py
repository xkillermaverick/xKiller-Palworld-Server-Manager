"""How the assistant talks, and what it may do for whom.

The host chooses for all servers, and each server can have its own choice. A personality only changes the tone: the rules of
the assistant and ``chatguard`` stand above it. What somebody may not have is left out before anybody thinks about it, where
that is possible: a model cannot tell what it was never told.
"""

from __future__ import annotations

ALL, ROLE, NOBODY = "all", "role", ""
WHO = ((ALL, "Everybody"), (ROLE, "People with a role"), (NOBODY, "Nobody"))
# From which rank on the website Chat Guard makes an exception. The names of the ranks are those of the website.
RANKS = (
    (NOBODY, "Nobody"),
    ("member", "Core and above"),
    ("moderator", "Premium and above"),
    ("admin", "Ultimate and above"),
    ("owner", "Apex"),
)
ON = "on"
OWN = "own"
MASKS = (
    ("friendly", "Friendly"),
    ("joker", "The joker"),
    ("gamer", "The teammate"),
    ("butler", "The butler"),
    ("coach", "The coach"),
    ("calm", "Calm and short"),
    (OWN, "In your own words"),
)
_TONES = {
    "friendly": "You are warm, quick and a little cheeky.",
    "joker": "You are in a silly mood: everything gets a joke, a pun or an absurd comparison, but never about what people are.",
    "gamer": "You are the teammate everybody wants: hyped, friendly trash talk, gaming slang.",
    "butler": "You are an old, impeccably polite butler with bone-dry humor, quietly appalled by what players do.",
    "coach": "You are a coach: direct, encouraging and practical, always with the next step.",
    "calm": "You are calm and say as little as possible, always kindly.",
}
LONGEST = 600
# The setting, its name, and what it means. ``strMayAsk`` comes before all others.
MAY = (
    ("strMayAsk", "Talk with it", ""),
    ("strMayTalk", "Talk about anything", "Otherwise only about the server and its game."),
    ("strMayTips", "Get help with the game", ""),
    ("strMayServer", "Hear about the server", "How full it is, its map, its rules and the next restart."),
    ("strMayRank", "Hear their own rank", ""),
    ("strMayNote", "Send notes to their own account", "With !note, to xkillerclan.com. Needs your xKiller account."),
    (
        "strMayDo",
        "Give orders",
        "“Joyeuse, restart the server”, kick or ban. Only for people who may use that command.",
    ),
    (
        "strMayHomework",
        "Get help with homework",
        "It explains the way there, also for code, and hands over nothing finished.",
    ),
    (
        "strMayBuild",
        "Have things built",
        "Code, websites, texts, pictures and videos. Joyeuse on the website looks at your rank there first.",
    ),
)
_ONLY = {
    "strMayTalk": "Only talk about this server and its game. Turn everything else down in a few friendly words.",
    "strMayTips": "Give no tips on how to play the game. Say kindly that people find that out together here.",
}


def style(strMask: str, strOwn: str, setNot: set[str]) -> str:
    """The words for a model: the tone, and what it leaves alone for whoever asks."""
    strTone = " ".join(strOwn.split())[:LONGEST] if strMask == OWN else _TONES.get(strMask, "")
    return " ".join([strTone or _TONES["friendly"], *(strOnly for strName, strOnly in _ONLY.items() if strName in setNot)])
