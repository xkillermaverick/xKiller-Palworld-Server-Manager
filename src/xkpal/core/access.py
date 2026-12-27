"""Who may do what: the rights there are, and the permission lists that give them.

The Discord and Telegram bots, the game chat, the control site and linked managers all use the same lists, so one
change counts everywhere.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Right:
    """One thing a person can be allowed to do."""

    strId: str
    strTitle: str
    strGroup: str


RIGHTS: tuple[Right, ...] = (
    Right("view", "See how the server is doing", "Server"),
    Right("power", "Start, stop and restart", "Server"),
    Right("force", "End a server that does not answer", "Server"),
    Right("save", "Save and back up", "Server"),
    Right("update", "Update the server and add-ons", "Server"),
    Right("command", "Type server commands", "Server"),
    Right("talk", "Write to the players", "Players"),
    Right("kick", "Remove players", "Players"),
    Right("ban", "Ban players and lift bans", "Players"),
    Right("give", "Give items and experience", "Players"),
    Right("settings", "Change settings", "World"),
    Right("world", "Restore backups and switch worlds", "World"),
    Right("mods", "Add and remove mods", "World"),
    Right("files", "Look at files", "Files"),
    Right("files_add", "Upload files", "Files"),
    Right("files_remove", "Remove files", "Files"),
    Right("events", "Read the event log", "App"),
    Right("people", "Add people and choose what they may do", "App"),
)
ALL = tuple(objRight.strId for objRight in RIGHTS)
BY_ID = {objRight.strId: objRight for objRight in RIGHTS}


@dataclass(slots=True)
class Role:
    """A permission list with a name."""

    strId: str = ""
    strName: str = ""
    lstRights: list[str] = field(default_factory=list)


# These four are always there and stay as they are. People who want something else add their own.
BUILT_IN: tuple[Role, ...] = (
    Role("viewer", "Viewer", ["view"]),
    Role("moderator", "Moderator", ["view", "talk", "save", "kick", "ban", "events"]),
    Role("admin", "Admin", [strId for strId in ALL if strId not in ("people", "command", "files_remove")]),
    Role("owner", "Owner", list(ALL)),
)


def roles(lstOwn: Sequence[Role]) -> list[Role]:
    """Every permission list there is: the four of the app, then the user's own."""
    return [*BUILT_IN, *lstOwn]


def rights(strRole: str, lstOwn: Sequence[Role]) -> frozenset[str]:
    """What a permission list allows. A list that was removed allows nothing."""
    for objRole in roles(lstOwn):
        if objRole.strId == strRole:
            return frozenset(objRole.lstRights) & frozenset(ALL)
    return frozenset()


def new_id(strName: str, itrTaken: Iterable[str]) -> str:
    """A short name for a new list that no other list has."""
    strPlain = "".join(strLetter if strLetter.isalnum() and strLetter.isascii() else "-" for strLetter in strName.lower())
    strPlain = strPlain.strip("-")[:30] or "list"
    setTaken = {*itrTaken, *(objRole.strId for objRole in BUILT_IN)}
    strId, intNumber = strPlain, 1
    while strId in setTaken:
        intNumber += 1
        strId = f"{strPlain}-{intNumber}"
    return strId


class NotAllowed(RuntimeError):
    """Somebody asked for something they may not do. Says so in words for that person."""


@dataclass(frozen=True, slots=True)
class Person:
    """Somebody who asks for something from outside the app."""

    strName: str
    setRights: frozenset[str]

    def may(self, strRight: str) -> bool:
        """Says if this person has a right."""
        return strRight in self.setRights

    def need(self, strRight: str) -> None:
        """Stops here when this person lacks a right."""
        if not self.may(strRight):
            raise NotAllowed("You do not have permission to do that.")
