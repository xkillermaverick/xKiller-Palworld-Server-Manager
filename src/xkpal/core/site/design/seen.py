"""What one visitor gets of a design: only the pages and elements that are meant for them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .outside import origin, player


@dataclass(frozen=True, slots=True)
class Guest:
    """Whoever looks at the website. Without a name nobody is signed in."""

    strName: str = ""
    strRole: str = ""
    # Whoever may change the website sees all of it.
    blnAll: bool = False
    blnLinked: bool = False

    def sees(self, strWho: str) -> bool:
        """Says if something meant for `strWho` is meant for this guest."""
        return strWho == "all" or self.blnAll or bool(self.strName and strWho in ("members", self.strRole))


def page_of(dicDesign: dict[str, Any], strSlug: str, objGuest: Guest) -> dict[str, Any] | None:
    """The page at this address with the elements that this guest sees. None when there is none for them."""
    dicPage = next((dicOne for dicOne in dicDesign["pages"] if dicOne["slug"] == strSlug), None)
    if dicPage is None or not objGuest.sees(dicPage["who"]):
        return None
    return {**dicPage, "blocks": [_ready(dicOne) for dicOne in dicPage["blocks"] if objGuest.sees(dicOne["who"])]}


def _ready(dicBlock: dict[str, Any]) -> dict[str, Any]:
    """An element as the browser needs it. A film gets the address of its player."""
    if dicBlock["kind"] != "video":
        return dicBlock
    return {**dicBlock, "with": {**dicBlock["with"], "player": player(dicBlock["with"]["address"])}}


def shown(dicDesign: dict[str, Any], strSlug: str, objGuest: Guest) -> dict[str, Any]:
    """Everything the browser needs to draw one page, and nothing about the pages this guest may not see."""
    dicPage = page_of(dicDesign, strSlug, objGuest)
    lstMenu = [
        {"title": dicOne["title"], "slug": dicOne["slug"]}
        for dicOne in dicDesign["pages"]
        if dicOne["menu"] and objGuest.sees(dicOne["who"])
    ]
    return {
        **{strPart: dicDesign[strPart] for strPart in ("own", "look", "top", "foot")},
        "menu": lstMenu,
        "page": dicPage,
        "guest": objGuest.strName,
    }


def embeds(dicPage: dict[str, Any] | None) -> list[str]:
    """The other websites that are shown inside this page. The browser is told to allow only these."""
    lstPlaces = []
    for dicBlock in dicPage["blocks"] if dicPage else []:
        strAddress = dicBlock["with"].get("address", "")
        if dicBlock["kind"] == "video":
            strAddress = dicBlock["with"]["player"]
        elif dicBlock["kind"] != "frame":
            continue
        lstPlaces.append(origin(strAddress))
    return [strPlace for strPlace in dict.fromkeys(lstPlaces) if strPlace]
