"""What is where: the order of the pages and of the cards on the dashboard, which ones are put away, and own names.

The app and its site both ask here. A page or a card that came with an update stands where it usually does, also when
the order was changed before there was one.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from .language import Name

if TYPE_CHECKING:
    from .settings.app import InterfaceSettings

# The entries in the list of pages, each with its usual name. Several pages can stand behind one, as tabs.
PAGES = {
    "dashboard": "Dashboard",
    "players": "Players",
    "map": "Map",
    "console": "Console",
    "world": "World",
    "backups": "Backups",
    "mods": "Mods",
    "automation": "Automation",
    "protection": "Protection",
    "remote": "Remote control",
    "servers": "Servers",
    "settings": "Settings",
}
# Without these nobody would find the way back.
FIXED = ("dashboard", "settings")
CARDS = {
    "numbers": "Numbers",
    "plans": "Upcoming",
    "players": "Playing now",
    "events": "Recent events",
    "message": "Message",
    "address": "Address",
}
LONGEST = 30
MOST = 60


def placed(itrKnown: Iterable[str], lstOrder: Iterable[str]) -> list[str]:
    """Every known one in the wanted order. One that is not in it comes behind the one that usually stands before it."""
    lstKnown = list(itrKnown)
    lstPlaced = [strOne for strOne in dict.fromkeys(lstOrder) if strOne in lstKnown]
    for intIndex, strOne in enumerate(lstKnown):
        if strOne in lstPlaced:
            continue
        strBefore = next((strOther for strOther in reversed(lstKnown[:intIndex]) if strOther in lstPlaced), "")
        lstPlaced.insert(lstPlaced.index(strBefore) + 1 if strBefore else 0, strOne)
    return lstPlaced


def pages(objInterface: InterfaceSettings, *, blnAll: bool = False) -> list[str]:
    """The entries of the list of pages in the user's order, without the ones they put away."""
    setAway = set() if blnAll else set(objInterface.lstPagesAway) - set(FIXED)
    return [strOne for strOne in placed(PAGES, objInterface.lstPages) if strOne not in setAway]


def cards(objInterface: InterfaceSettings, *, blnAll: bool = False) -> list[str]:
    """The cards of the dashboard in the user's order, without the ones they put away."""
    setAway = set() if blnAll else set(objInterface.lstCardsAway)
    return [strOne for strOne in placed(CARDS, objInterface.lstCards) if strOne not in setAway]


def name(objInterface: InterfaceSettings, strPage: str) -> str:
    """What an entry is called: the user's own name for it, or the usual one."""
    strOwn = objInterface.dicPageNames.get(strPage, "")
    return Name(strOwn) if strOwn else PAGES[strPage]


def words(varText: Any) -> str:
    """A name somebody gave, short and on one line."""
    return " ".join("".join(filter(str.isprintable, str(varText or ""))).split())[:LONGEST]


def row(objInterface: InterfaceSettings) -> dict[str, Any]:
    """The arrangement as it stands in a file."""
    return {
        "pages": pages(objInterface, blnAll=True),
        "pages_away": [strOne for strOne in objInterface.lstPagesAway if strOne in PAGES],
        "names": {strOne: strName for strOne, strName in objInterface.dicPageNames.items() if strOne in PAGES},
        "cards": cards(objInterface, blnAll=True),
        "cards_away": [strOne for strOne in objInterface.lstCardsAway if strOne in CARDS],
    }


def checked(varRow: Any) -> dict[str, Any]:
    """The arrangement from a file with only what is known. An entry this version does not have is left out."""
    dicRow: Mapping[str, Any] = varRow if isinstance(varRow, dict) else {}

    def known(strKey: str, dicKnown: Mapping[str, str]) -> list[str]:
        """The entries of one list that there really are, each once."""
        varList = dicRow.get(strKey)
        lstGiven = varList[:MOST] if isinstance(varList, list) else []
        return list(dict.fromkeys(strOne for strOne in lstGiven if isinstance(strOne, str) and strOne in dicKnown))

    varNames = dicRow.get("names")
    dicNames = varNames if isinstance(varNames, dict) else {}
    return {
        "pages": known("pages", PAGES),
        "pages_away": [strOne for strOne in known("pages_away", PAGES) if strOne not in FIXED],
        "names": {strOne: words(dicNames[strOne]) for strOne in PAGES if words(dicNames.get(strOne))},
        "cards": known("cards", CARDS),
        "cards_away": known("cards_away", CARDS),
    }


def use(objInterface: InterfaceSettings, dicRow: Mapping[str, Any]) -> None:
    """Takes over an arrangement that was checked."""
    objInterface.lstPages, objInterface.lstPagesAway = dicRow["pages"], dicRow["pages_away"]
    objInterface.lstCards, objInterface.lstCardsAway = dicRow["cards"], dicRow["cards_away"]
    objInterface.dicPageNames = dicRow["names"]
