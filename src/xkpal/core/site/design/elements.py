"""Everything a page of the website can be built from.

Each element is one entry in the list below: its name, its icon and the things that can be set about it. The page maker
builds its forms from this list, and ``check.py`` uses it to look at what arrives. A new element needs an entry here and a
function with the same name in ``assets/site/home/content.js`` or ``live.js``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# What the values of a field are. "link" can also lead to a page of this website, "address" is always
# somewhere else, and "rows" is a list of entries with fields of their own.
LINE, TEXT, NUMBER, SWITCH, CHOICE, PICTURE, FILE, LINK, ADDRESS, WHEN, ICON, KEYS, ROWS = (
    *("line", "text", "number", "switch", "choice", "picture", "file", "link", "address", "when", "icon", "keys", "rows"),
)
MOST_ROWS = 100
ALIGN = (("left", "Left"), ("center", "Center"))
CONTENT, SERVER = "Content", "Palworld"


@dataclass(frozen=True, slots=True)
class Field:
    """One thing that can be set about an element."""

    strId: str
    strTitle: str
    strKind: str = LINE
    varUsual: Any = ""
    # The choices as (value, words). For a number, the least and the most.
    tupChoices: tuple[tuple[str, str], ...] = ()
    tupRange: tuple[int, int] = (0, 100)
    # The fields of each entry of a list.
    tupFields: tuple[Field, ...] = ()


@dataclass(frozen=True, slots=True)
class Element:
    """One kind of element."""

    strId: str
    strTitle: str
    strIcon: str
    strGroup: str
    tupFields: tuple[Field, ...] = ()
    # How many of the twelve columns it takes at first, and what lies behind it.
    intWide: int = 12
    strBack: str = "plain"


TITLE = Field("title", "Title")
WORDS = Field("text", "Text", TEXT)
SIDE = Field("align", "Align", CHOICE, "left", ALIGN)
PLACE = Field("link", "Link to", LINK)
IMAGE = Field("picture", "Picture", PICTURE)

# The landscapes of the app. Without a choice it is the one the app shows.
LANDS = (("", "Same as the app"), ("hills", "Hills"), ("snow", "Snow"), ("desert", "Desert"), ("volcano", "Volcano"))

# What the numbers of the server can be about.
FACTS = (
    ("players", "Players"),
    ("day", "World day"),
    ("uptime", "Uptime"),
    ("restart", "Next restart"),
    ("backup", "Last backup"),
    ("speed", "Server speed"),
    ("bases", "Bases"),
    ("version", "Version"),
)
# The settings people ask about most. Any other one can be added in the page maker.
SETTINGS = (
    *("ExpRate", "PalCaptureRate", "PalSpawnNumRate", "CollectionDropRate", "EnemyDropItemRate", "WorkSpeedRate"),
    *("DeathPenalty", "bIsPvP", "GuildPlayerMaxNum", "BaseCampWorkerMaxNum", "PalEggDefaultHatchingTime"),
)

ELEMENTS: tuple[Element, ...] = (
    Element(
        "banner",
        "Banner",
        "image",
        CONTENT,
        (
            TITLE,
            WORDS,
            Field("button", "Button"),
            PLACE,
            Field("button2", "Second button"),
            Field("link2", "Link to", LINK),
            Field(
                "back",
                "Background",
                CHOICE,
                "landscape",
                (("landscape", "Landscape"), ("picture", "Picture"), ("video", "Video"), ("color", "Accent color")),
            ),
            Field("land", "Landscape", CHOICE, "", LANDS),
            IMAGE,
            Field("film", "Video", FILE),
            Field("high", "Height", CHOICE, "medium", (("low", "Low"), ("medium", "Medium"), ("tall", "Tall"))),
            Field("full", "Full width", SWITCH, True),
            SIDE,
        ),
    ),
    Element("heading", "Heading", "heading", CONTENT, (TITLE, WORDS, SIDE)),
    Element("text", "Text", "text", CONTENT, (WORDS, SIDE)),
    Element(
        "picture",
        "Picture",
        "image",
        CONTENT,
        (
            IMAGE,
            Field("about", "Description"),
            Field("caption", "Caption"),
            PLACE,
            Field(
                "shape",
                "Shape",
                CHOICE,
                "natural",
                (("natural", "Original"), ("wide", "Wide"), ("square", "Square"), ("round", "Round")),
            ),
        ),
        6,
    ),
    Element(
        "gallery",
        "Gallery",
        "images",
        CONTENT,
        (TITLE, Field("rows", "Pictures", ROWS, (), tupFields=(IMAGE, Field("caption", "Caption")))),
    ),
    Element(
        "video",
        "Video",
        "video",
        CONTENT,
        (TITLE, Field("address", "YouTube or Vimeo link", ADDRESS), Field("film", "Or a file", FILE)),
        6,
    ),
    Element(
        "buttons",
        "Buttons",
        "square-mouse-pointer",
        CONTENT,
        (
            Field(
                "rows",
                "Buttons",
                ROWS,
                (),
                tupFields=(Field("title", "Text"), PLACE, Field("main", "Highlighted", SWITCH, False)),
            ),
            SIDE,
        ),
    ),
    Element(
        "cards",
        "Cards",
        "layout-grid",
        CONTENT,
        (TITLE, Field("rows", "Cards", ROWS, (), tupFields=(Field("icon", "Icon", ICON), IMAGE, TITLE, WORDS, PLACE))),
    ),
    Element(
        "questions",
        "Questions",
        "circle-question-mark",
        CONTENT,
        (TITLE, Field("rows", "Questions", ROWS, (), tupFields=(Field("title", "Question"), Field("text", "Answer", TEXT)))),
        strBack="card",
    ),
    Element(
        "countdown",
        "Countdown",
        "timer",
        CONTENT,
        (TITLE, Field("when", "Date", WHEN, 0), Field("done", "Text at the end")),
        6,
        "card",
    ),
    Element(
        "news",
        "News",
        "newspaper",
        CONTENT,
        (
            TITLE,
            Field("most", "Show", NUMBER, 5, tupRange=(1, 50)),
            Field("rows", "News", ROWS, (), tupFields=(Field("when", "Date", WHEN, 0), TITLE, WORDS, IMAGE)),
        ),
    ),
    Element(
        "rules",
        "Rules",
        "scroll-text",
        CONTENT,
        (TITLE, Field("rows", "Rules", ROWS, (), tupFields=(Field("title", "Rule"), Field("text", "Details", TEXT)))),
        strBack="card",
    ),
    Element(
        "team",
        "Team",
        "users-round",
        CONTENT,
        (TITLE, Field("rows", "People", ROWS, (), tupFields=(Field("title", "Name"), Field("text", "Role"), IMAGE, PLACE))),
    ),
    Element(
        "downloads",
        "Downloads",
        "download",
        CONTENT,
        (TITLE, Field("rows", "Files", ROWS, (), tupFields=(TITLE, WORDS, Field("file", "File", FILE), PLACE))),
        strBack="card",
    ),
    Element(
        "discord",
        "Discord",
        "messages-square",
        CONTENT,
        (TITLE, WORDS, Field("link", "Invite link", ADDRESS), Field("server", "Server ID for the live list")),
        6,
        "card",
    ),
    Element("quote", "Quote", "quote", CONTENT, (WORDS, Field("title", "Name"))),
    Element(
        "frame",
        "Other website",
        "app-window",
        CONTENT,
        (TITLE, Field("address", "Address", ADDRESS), Field("high", "Height", NUMBER, 480, tupRange=(120, 2000))),
    ),
    Element(
        "games",
        "Servers of other games",
        "gamepad-2",
        CONTENT,
        (TITLE, Field("address", "Address for players"), Field("names", "Player names", SWITCH, False)),
        6,
        "card",
    ),
    Element(
        "space",
        "Space",
        "separator-horizontal",
        CONTENT,
        (Field("high", "Height", NUMBER, 32, tupRange=(0, 400)), Field("line", "Line", SWITCH, False)),
    ),
    Element(
        "status", "Server status", "activity", SERVER, (TITLE, Field("names", "Player names", SWITCH, False)), 6, "card"
    ),
    Element(
        "join",
        "How to join",
        "log-in",
        SERVER,
        (TITLE, Field("address", "Address for players"), Field("text", "Text", TEXT), Field("steps", "Steps", SWITCH, True)),
        6,
        "card",
    ),
    Element(
        "facts",
        "Numbers",
        "gauge",
        SERVER,
        (TITLE, Field("keys", "Show", KEYS, ("players", "day", "restart", "backup"), FACTS)),
    ),
    Element("players", "Players online", "users", SERVER, (TITLE, Field("levels", "Levels", SWITCH, True)), 6, "card"),
    Element(
        "best",
        "Top players",
        "trophy",
        SERVER,
        (
            TITLE,
            Field("order", "Order", CHOICE, "level", (("level", "Level"), ("time", "Time played"))),
            Field("most", "Show", NUMBER, 10, tupRange=(3, 100)),
        ),
        6,
        "card",
    ),
    Element(
        "seasons",
        "Past seasons",
        "crown",
        SERVER,
        (TITLE, Field("most", "Players for each season", NUMBER, 3, tupRange=(1, 20))),
        6,
        "card",
    ),
    Element(
        "uptime",
        "Time online",
        "activity",
        SERVER,
        (
            TITLE,
            Field("most", "Days", NUMBER, 30, tupRange=(7, 90)),
            Field("plans", "Planned maintenance", SWITCH, True),
        ),
        12,
        "card",
    ),
    Element("guilds", "Guilds", "flag", SERVER, (TITLE, Field("most", "Show", NUMBER, 10, tupRange=(3, 100))), 6, "card"),
    Element(
        "map",
        "Live map",
        "map",
        SERVER,
        (
            TITLE,
            Field("bases", "Bases", SWITCH, True),
            Field("people", "Players", SWITCH, False),
            Field("names", "Player names", SWITCH, False),
        ),
        strBack="card",
    ),
    Element(
        "settings", "World settings", "sliders-horizontal", SERVER, (TITLE, Field("keys", "Show", KEYS, SETTINGS)), 6, "card"
    ),
    Element("mods", "Mods", "puzzle", SERVER, (TITLE, WORDS), 6, "card"),
)
BY_ID = {objElement.strId: objElement for objElement in ELEMENTS}


def _row(objField: Field) -> dict[str, Any]:
    """One field for the page maker."""
    return {
        "id": objField.strId,
        "title": objField.strTitle,
        "kind": objField.strKind,
        "usual": list(objField.varUsual) if isinstance(objField.varUsual, tuple) else objField.varUsual,
        "choices": [list(tupOne) for tupOne in objField.tupChoices],
        "range": list(objField.tupRange),
        "fields": [_row(objOne) for objOne in objField.tupFields],
    }


def listed() -> list[dict[str, Any]]:
    """The whole list for the page maker."""
    return [
        {
            "id": objElement.strId,
            "title": objElement.strTitle,
            "icon": objElement.strIcon,
            "group": objElement.strGroup,
            "wide": objElement.intWide,
            "back": objElement.strBack,
            "fields": [_row(objField) for objField in objElement.tupFields],
        }
        for objElement in ELEMENTS
    ]
