"""Looks at a design before anything keeps or shows it.

A design comes from the page maker, from a file or from an older version of this app. Whatever it holds, only known
elements with known values get past here, so the rest of the app never has to wonder.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from . import elements, looks
from .elements import Element, Field

FORMAT = 1
MOST_PAGES, MOST_BLOCKS = 40, 200
LINE, TEXT = 300, 20_000
LONGEST_STYLE = 60_000
# What a link may begin with. Everything else, above all scripts, is left out.
SCHEMES = frozenset(("http", "https", "mailto", "steam", "discord", "tel"))
# Addresses the site needs for itself.
TAKEN = frozenset(("api", "control", "site", "page", "icons", "images", "languages", "plug-ins", "media"))
MEDIA = re.compile(r"[0-9a-f]{16}\.[a-z0-9]{1,8}")
SHORT = re.compile(r"[a-z0-9]{1,16}")
# Who sees a page or an element: everybody, everybody who is signed in, or the ID of a role.
WHO = ("all", "members")
ROLE = re.compile(r"[a-z0-9-]{1,40}")
BACKS = ("plain", "card", "tint", "accent")
OFF = ("", "phone", "computer")


def words(varValue: Any, intMost: int = LINE) -> str:
    """A text of at most this length, without signs that cannot be seen."""
    if not isinstance(varValue, str):
        return ""
    strText = varValue.replace("\r\n", "\n")
    return "".join(strOne for strOne in strText if strOne.isprintable() or strOne in "\n\t\u200d")[:intMost]


def link(varValue: Any) -> str:
    """An address that is safe to follow: a page of this site, or one of the known kinds."""
    # A browser leaves out tabs and line ends inside an address, so they could hide where it leads.
    strLink = re.sub(r"[\x00-\x1f]", "", words(varValue, 1000)).strip()
    if not strLink or strLink.startswith(("/", "#")):
        # Two slashes would lead to another site while looking like this one.
        return "" if strLink.startswith(("//", "/\\")) else strLink
    try:
        strKind = urlsplit(strLink).scheme.lower()
    except ValueError:
        return ""
    if strKind in SCHEMES:
        return strLink
    # Somebody who types example.com means the website of that name.
    return f"https://{strLink}" if re.match(r"[\w-]+(\.[\w-]+)+([/:?#]|$)", strLink) else ""


def number(varValue: Any, intUsual: int, intLeast: int, intMost: int) -> int:
    """A whole number between two others."""
    try:
        return min(intMost, max(intLeast, int(float(varValue))))
    except (TypeError, ValueError, OverflowError):
        return intUsual


def one_of(varValue: Any, itrKnown: Any, strUsual: str) -> str:
    """One of the known words, or the usual one."""
    return varValue if isinstance(varValue, str) and varValue in itrKnown else strUsual


def media(varValue: Any) -> str:
    """The name of an uploaded file."""
    return varValue if isinstance(varValue, str) and MEDIA.fullmatch(varValue) else ""


def _short(varValue: Any) -> str:
    """An ID, or a new one."""
    return varValue if isinstance(varValue, str) and SHORT.fullmatch(varValue) else secrets.token_hex(4)


def _list(varValue: Any, intMost: int) -> list[Any]:
    """A list with at most so many entries."""
    return varValue[:intMost] if isinstance(varValue, list) else []


def _table(varValue: Any) -> Mapping[str, Any]:
    """A table, or an empty one."""
    return varValue if isinstance(varValue, dict) else {}


def _value(objField: Field, varValue: Any) -> Any:
    """What a field may hold."""
    match objField.strKind:
        case elements.TEXT:
            return words(varValue, TEXT)
        case elements.NUMBER:
            return number(varValue, objField.varUsual, *objField.tupRange)
        case elements.WHEN:
            return number(varValue, 0, 0, 32_503_680_000)
        case elements.SWITCH:
            return varValue if isinstance(varValue, bool) else objField.varUsual
        case elements.CHOICE:
            return one_of(varValue, [strOne for strOne, _strWords in objField.tupChoices], objField.varUsual)
        case elements.PICTURE | elements.FILE:
            return media(varValue)
        case elements.LINK | elements.ADDRESS:
            return link(varValue)
        case elements.ICON:
            return varValue if isinstance(varValue, str) and re.fullmatch(r"[a-z0-9-]{1,40}", varValue) else ""
        case elements.KEYS:
            lstKeys = [strOne for strOne in _list(varValue, 200) if isinstance(strOne, str) and strOne.isascii()]
            return list(dict.fromkeys(strOne[:60] for strOne in lstKeys))
        case elements.ROWS:
            return [_fields(objField.tupFields, varOne) for varOne in _list(varValue, elements.MOST_ROWS)]
        case _:
            return words(varValue)


def _fields(tupFields: tuple[Field, ...], varValue: Any) -> dict[str, Any]:
    """Every field of an element, with its usual value when it is missing."""
    dicGiven = _table(varValue)
    dicFound = {}
    for objField in tupFields:
        varUsual = list(objField.varUsual) if isinstance(objField.varUsual, tuple) else objField.varUsual
        dicFound[objField.strId] = _value(objField, dicGiven.get(objField.strId, varUsual))
    return dicFound


def block(varValue: Any) -> dict[str, Any] | None:
    """One element on a page. None when this version does not know it."""
    dicGiven = _table(varValue)
    objElement: Element | None = elements.BY_ID.get(str(dicGiven.get("kind", "")))
    if objElement is None:
        return None
    return {
        "id": _short(dicGiven.get("id")),
        "kind": objElement.strId,
        "wide": number(dicGiven.get("wide"), objElement.intWide, 2, 12),
        "half": bool(dicGiven.get("half", False)),
        "off": one_of(dicGiven.get("off"), OFF, ""),
        "who": _who(dicGiven.get("who")),
        "back": one_of(dicGiven.get("back"), BACKS, objElement.strBack),
        "with": _fields(objElement.tupFields, dicGiven.get("with")),
    }


def _who(varValue: Any) -> str:
    """Who gets to see something: everybody, whoever is signed in, or a role."""
    return varValue if varValue in WHO or (isinstance(varValue, str) and ROLE.fullmatch(varValue)) else "all"


def slug(strText: str, setTaken: set[str]) -> str:
    """The end of the address of a page. No two pages have the same."""
    strPlain = re.sub(r"[^a-z0-9]+", "-", strText.lower()).strip("-")[:60] or "page"
    strSlug, intNumber = strPlain, 1
    while strSlug in setTaken or strSlug in TAKEN:
        intNumber += 1
        strSlug = f"{strPlain}-{intNumber}"
    return strSlug


def _page(varValue: Any, blnFirst: bool, setTaken: set[str]) -> dict[str, Any]:
    """One page with everything on it. The first one is what visitors see first."""
    dicGiven = _table(varValue)
    lstBlocks, setIds = [], set()
    for varOne in _list(dicGiven.get("blocks"), MOST_BLOCKS):
        if (dicBlock := block(varOne)) is None:
            continue
        # Two elements with the same ID would share their live values.
        while dicBlock["id"] in setIds:
            dicBlock["id"] = secrets.token_hex(4)
        setIds.add(dicBlock["id"])
        lstBlocks.append(dicBlock)
    strTitle = words(dicGiven.get("title"), 80).strip() or "Page"
    strSlug = "" if blnFirst else slug(words(dicGiven.get("slug"), 80) or strTitle, setTaken)
    setTaken.add(strSlug)
    return {
        "id": _short(dicGiven.get("id")),
        "slug": strSlug,
        "title": strTitle,
        "about": words(dicGiven.get("about")).strip(),
        "who": _who(dicGiven.get("who")),
        "menu": bool(dicGiven.get("menu", True)),
        "blocks": lstBlocks,
    }


def _links(varValue: Any) -> list[dict[str, str]]:
    """The links at the end of every page."""
    lstLinks = [
        {"title": words(_table(varOne).get("title"), 80), "link": link(_table(varOne).get("link"))}
        for varOne in _list(varValue, 30)
    ]
    return [dicOne for dicOne in lstLinks if dicOne["title"] or dicOne["link"]]


def design(varValue: Any) -> dict[str, Any]:
    """The whole website. Whatever is wrong in it is left out or gets its usual value."""
    dicGiven = _table(varValue)
    dicTop, dicFoot, dicLoader = (_table(dicGiven.get(strOne)) for strOne in ("top", "foot", "loader"))
    setTaken: set[str] = set()
    lstPages = [_page(varOne, not intAt, setTaken) for intAt, varOne in enumerate(_list(dicGiven.get("pages"), MOST_PAGES))]
    return {
        "format": FORMAT,
        # Words that came with the app are translated for each visitor. Once somebody writes their own, they stay as they are.
        "own": bool(dicGiven.get("own", False)),
        "look": looks.check(dicGiven.get("look")),
        "style": words(dicGiven.get("style"), LONGEST_STYLE),
        "loader": {
            "kind": one_of(dicLoader.get("kind"), looks.LOADERS, "orbit"),
            "logo": bool(dicLoader.get("logo", True)),
            "text": words(dicLoader.get("text"), 80),
        },
        "top": {
            "name": words(dicTop.get("name"), 60).strip(),
            "logo": media(dicTop.get("logo")),
            "tab": media(dicTop.get("tab")),
            "kind": one_of(dicTop.get("kind"), looks.TOPS, "bar"),
            "button": words(dicTop.get("button"), 40).strip(),
            "link": link(dicTop.get("link")),
            "looks": bool(dicTop.get("looks", True)),
            "languages": bool(dicTop.get("languages", True)),
            "control": bool(dicTop.get("control", True)),
        },
        "foot": {"text": words(dicFoot.get("text"), 1000), "links": _links(dicFoot.get("links"))},
        # Search engines find the website only when its owner wants that.
        "found": bool(dicGiven.get("found", False)),
        "pages": lstPages or [_page({"title": "Home"}, True, setTaken)],
    }


def used_media(varValue: Any) -> set[str]:
    """Every uploaded file that a design uses, wherever it stands."""
    if isinstance(varValue, dict):
        return {strOne for varOne in varValue.values() for strOne in used_media(varOne)}
    if isinstance(varValue, list):
        return {strOne for varOne in varValue for strOne in used_media(varOne)}
    return {varValue} if isinstance(varValue, str) and MEDIA.fullmatch(varValue) else set()
