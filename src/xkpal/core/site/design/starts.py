"""Ready-made websites to begin with. The first one is what a new website looks like before anybody changes it.

The words here are ordinary texts of the app, so visitors read them in their own language until somebody writes better
ones. Every template is a plain design, the same as one from the page maker.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any


def _put(strKind: str, intWide: int = 12, strBack: str = "", **dicWith: Any) -> dict[str, Any]:
    """One element. Without a surface it gets the usual one."""
    return {"kind": strKind, "wide": intWide, "with": dicWith} | ({"back": strBack} if strBack else {})


def _page(strTitle: str, *tupBlocks: dict[str, Any], strSlug: str = "") -> dict[str, Any]:
    """One page."""
    return {"title": strTitle, "slug": strSlug or strTitle.lower(), "blocks": list(tupBlocks)}


def _rows(*tupPairs: tuple[str, str]) -> list[dict[str, str]]:
    """A list of titles, each with a text."""
    return [{"title": strTitle, "text": strText} for strTitle, strText in tupPairs]


def _soon(intDays: int) -> int:
    """A full hour some days from now, for a countdown."""
    return int(time.time()) // 3600 * 3600 + intDays * 86400


RULES = _rows(
    ("Be kind", "No insults, no hate, no harassment."),
    ("Play fair", "No cheats, no exploits, no duplicated items."),
    ("Respect other bases", "Do not block, raid or take over what others built."),
    ("Report bugs", "Tell the team instead of using them."),
)


def _join() -> dict[str, Any]:
    """How to join, the same in every template."""
    return _put("join", 6, title="Join the server")


def _server() -> dict[str, Any]:
    """The page about the server."""
    return _page(
        "Server",
        _put("facts", keys=["players", "day", "uptime", "restart", "backup", "version"]),
        _put("map", title="Live map"),
        _put("settings", 6, title="World settings"),
        _put("mods", 6, title="Mods"),
    )


def first() -> dict[str, Any]:
    """A small clean website that is right for every server."""
    return {
        "look": {"back": "plain"},
        "pages": [
            _page(
                "Home",
                _put(
                    "banner", title="", text="", button="Join", link="#join", button2="World settings", link2="/page/server"
                ),
                _put("status", 6, title="Server status"),
                _join(),
                _put("facts", keys=["day", "bases", "restart", "backup"]),
                _put("players", 6, title="Players online"),
                _put("best", 6, title="Top players"),
            ),
            _server(),
        ],
    }


def clan() -> dict[str, Any]:
    """For a clan that plays together."""
    return {
        "look": {
            "theme": "midnight",
            "mode": "dark",
            "heads": "narrow",
            "surface": "glass",
            "back": "gradient",
            "round": 12,
        },
        "loader": {"kind": "ring"},
        "pages": [
            _page(
                "Home",
                _put(
                    "banner",
                    title="Our clan",
                    text="One world, one team.",
                    button="Join us",
                    link="/page/join",
                    high="tall",
                    align="center",
                    land="snow",
                ),
                _put("facts", keys=["players", "day", "bases", "uptime"]),
                _put("news", 7, title="News", most=3, rows=[{"title": "Welcome", "text": "The website is online."}]),
                _put("players", 5, title="Players online"),
                _put(
                    "team",
                    title="The team",
                    rows=[{"title": "Your name", "text": "Leader"}, {"title": "Your name", "text": "Officer"}],
                ),
            ),
            _page(
                "Join",
                _join(),
                _put("discord", 6, title="Discord", text="Say hello before you join."),
                _put("rules", title="Rules", rows=RULES),
            ),
            _server(),
        ],
    }


def community() -> dict[str, Any]:
    """For an open server with many players."""
    return {
        "look": {"theme": "forest", "font": "inter", "heads": "round", "round": 24, "back": "plain"},
        "pages": [
            _page(
                "Home",
                _put("banner", title="", text="Everybody is welcome.", button="Join", link="#join", high="medium"),
                _put("status", 6, title="Server status", names=True),
                _join(),
                _put(
                    "cards",
                    title="Why play here",
                    rows=[
                        {"icon": "heart", "title": "Friendly", "text": "The team is there when you need it."},
                        {"icon": "shield-check", "title": "Safe", "text": "The world is backed up every day."},
                        {"icon": "sparkles", "title": "Always new", "text": "Events and seasons all year."},
                    ],
                ),
                _put("news", title="News", rows=[{"title": "Welcome", "text": "The website is online."}]),
            ),
            _page(
                "Rules",
                _put("rules", title="Rules", rows=RULES),
                _put(
                    "questions",
                    title="Questions",
                    rows=_rows(
                        ("Can I play on Xbox or PlayStation?", "Yes, if the server allows your platform."),
                        ("What happens when I die?", "Look at the world settings on the page Server."),
                    ),
                ),
            ),
            _page("Players", _put("best", 6, title="Top players", most=20), _put("guilds", 6, title="Guilds", most=20)),
            _server(),
        ],
    }


def story() -> dict[str, Any]:
    """For role play."""
    return {
        "look": {
            "theme": "paper",
            "font": "serif",
            "heads": "serif",
            "round": 6,
            "surface": "line",
            "shadow": "none",
            "wide": 960,
        },
        "loader": {"kind": "pulse"},
        "pages": [
            _page(
                "Home",
                _put(
                    "banner",
                    title="Your story begins",
                    text="A world with its own laws and legends.",
                    high="tall",
                    land="desert",
                ),
                _put("quote", text="The tree remembers everyone who came before.", title="Island saying"),
                _put("heading", title="The world"),
                _put("text", text="Write here where the story takes place, who rules, and what happened before."),
                _put("countdown", 6, title="Next chapter", when=_soon(14), done="It has begun."),
                _join(),
            ),
            _page("Characters", _put("team", title="Characters", rows=[{"title": "Name", "text": "Who they are"}])),
            _page(
                "Rules",
                _put(
                    "rules", title="Rules", rows=[*RULES, *_rows(("Stay in character", "Use the game chat for the story."))]
                ),
            ),
        ],
    }


def battle() -> dict[str, Any]:
    """For players against players, in seasons."""
    return {
        "look": {
            "theme": "ember",
            "mode": "dark",
            "heads": "narrow",
            "round": 4,
            "surface": "line",
            "back": "landscape",
            "dim": 70,
        },
        "loader": {"kind": "bar"},
        "pages": [
            _page(
                "Home",
                _put(
                    "banner",
                    title="Season 1",
                    text="Build. Raid. Rule.",
                    button="Fight",
                    link="#join",
                    high="tall",
                    land="volcano",
                ),
                _put("countdown", 6, title="The season ends in", when=_soon(30), done="The season is over."),
                _put("status", 6, title="Server status"),
                _put("guilds", 6, title="Guilds"),
                _put("best", 6, title="Top players"),
                _join(),
                _put("settings", 6, title="World settings"),
            ),
            _page("Rules", _put("rules", title="Rules", rows=[RULES[0], RULES[1], RULES[3]])),
        ],
    }


def school() -> dict[str, Any]:
    """For a school, a club or a charity."""
    return {
        "look": {"theme": "", "accent": "green", "font": "system", "heads": "system", "round": 14},
        "loader": {"kind": "none"},
        "pages": [
            _page(
                "Home",
                _put("banner", title="Our club", text="We play, build and learn together.", high="low"),
                _put("news", 7, title="Dates", rows=[{"title": "First meeting", "text": "Everybody brings an idea."}]),
                _put("status", 5, title="Server status"),
                _put(
                    "questions",
                    title="For parents",
                    rows=_rows(
                        ("Who can join?", "Only members with an invitation."),
                        ("Who looks after the server?", "Write the names of the adults here."),
                    ),
                ),
            ),
            _page("Rules", _put("rules", title="Rules", rows=RULES)),
        ],
    }


def shop() -> dict[str, Any]:
    """For somebody who offers servers to others."""
    return {
        "look": {"theme": "frost", "round": 18, "shadow": "deep"},
        "pages": [
            _page(
                "Home",
                _put(
                    "banner",
                    title="Palworld servers",
                    text="Ready to play in minutes.",
                    button="Contact",
                    link="/page/contact",
                ),
                _put(
                    "cards",
                    title="Plans",
                    rows=[
                        {"icon": "users", "title": "Small", "text": "Up to 8 players"},
                        {"icon": "users-round", "title": "Medium", "text": "Up to 16 players"},
                        {"icon": "crown", "title": "Large", "text": "Up to 32 players"},
                    ],
                ),
                _put("facts", keys=["uptime", "speed", "backup", "version"]),
                _put("questions", title="Questions", rows=_rows(("Can I use mods?", "Write your answer here."))),
            ),
            _page(
                "Contact",
                _put("discord", 6, title="Discord"),
                _put("text", 6, "card", text="Write here how people reach you."),
            ),
        ],
    }


# Every template: its ID, its name and what makes it.
STARTS: tuple[tuple[str, str, Callable[[], dict[str, Any]]], ...] = (
    ("first", "Simple", first),
    ("clan", "Clan", clan),
    ("community", "Community", community),
    ("story", "Role play", story),
    ("battle", "PvP season", battle),
    ("school", "School or club", school),
    ("shop", "Server hosting", shop),
)


def listed() -> list[dict[str, Any]]:
    """Every template for the page maker."""
    from .check import design

    return [{"id": strId, "title": strTitle, "design": design(fncMake())} for strId, strTitle, fncMake in STARTS]
