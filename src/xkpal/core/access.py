"""Who may do what: the rights there are, and the roles that give them.

The Discord and Telegram bots, the game chat, the control panel and linked managers all use the same lists, so one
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
    Right("view", "View status", "Server"),
    Right("power", "Start, stop and restart", "Server"),
    Right("force", "Force stop", "Server"),
    Right("save", "Save and back up", "Server"),
    Right("update", "Install updates", "Server"),
    Right("command", "Use the console", "Server"),
    Right("talk", "Send messages", "Players"),
    Right("kick", "Kick players", "Players"),
    Right("ban", "Ban players", "Players"),
    Right("give", "Give items and XP", "Players"),
    Right("settings", "Change settings", "World"),
    Right("world", "Restore backups and worlds", "World"),
    Right("edit", "Use the save editor", "World"),
    Right("mods", "Manage mods", "World"),
    Right("files", "View files", "Files"),
    Right("files_add", "Upload files", "Files"),
    Right("files_remove", "Delete files", "Files"),
    Right("events", "View events", "App"),
    Right("design", "Edit website", "App"),
    Right("sites", "Manage other websites", "App"),
    Right("games", "Manage other games", "App"),
    Right("people", "Manage people", "App"),
)
ALL = tuple(objRight.strId for objRight in RIGHTS)
BY_ID = {objRight.strId: objRight for objRight in RIGHTS}


@dataclass(slots=True)
class Role:
    """A role with a name."""

    strId: str = ""
    strName: str = ""
    lstRights: list[str] = field(default_factory=list)


# These four are always there and keep their rights. People who want something else add their own.
BUILT_IN: tuple[Role, ...] = (
    Role("viewer", "Watcher", ["view"]),
    Role("moderator", "Helper", ["view", "talk", "save", "kick", "ban", "events"]),
    Role("admin", "Manager", [strId for strId in ALL if strId not in ("people", "command", "files_remove")]),
    Role("owner", "Founder", list(ALL)),
)


def roles(lstOwn: Sequence[Role]) -> list[Role]:
    """Every role there is: the four of the app, then the user's own. One with the ID of the four only renames it."""
    dicNames = {objRole.strId: objRole.strName for objRole in lstOwn if objRole.strName}
    lstFirst = [Role(objRole.strId, dicNames.get(objRole.strId, objRole.strName), objRole.lstRights) for objRole in BUILT_IN]
    return [*lstFirst, *own(lstOwn)]


def own(lstOwn: Sequence[Role]) -> list[Role]:
    """The roles the user made, without the new names of the first four."""
    setFirst = {objRole.strId for objRole in BUILT_IN}
    return [objRole for objRole in lstOwn if objRole.strId not in setFirst]


def rights(strRole: str, lstOwn: Sequence[Role]) -> frozenset[str]:
    """What a role allows. A list that was removed allows nothing."""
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
    # The most players this person may allow on the server. 0 means there is no limit.
    intPlayers: int = 0

    def may(self, strRight: str) -> bool:
        """Says if this person has a right."""
        return strRight in self.setRights

    def need(self, strRight: str) -> None:
        """Stops here when this person lacks a right."""
        if not self.may(strRight):
            raise NotAllowed("You do not have permission to do that.")
