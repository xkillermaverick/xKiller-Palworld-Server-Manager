"""The servers of other games on the control panel: how they do, their console, their settings and their backups.

Whoever breaks in here must not get at the computer itself. So the folder, the account at Steam and free words behind a
program are only changed in the app, and a new server always gets a folder that the app makes. Of the settings that stand
in the start line, only those that are chosen from a list, turned on or off, or a number can be changed here.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ...games import catalog, houserules
from ...games.mods import Mods
from ...games.server import RULES, RULES_PAGE, GameServer
from ...games.stores import Mod
from ...games.talking import TalkError
from ...process import LaunchError
from ...tasks import Task
from ...websites import copies
from ..people import SiteError
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ...parts.games import Games
    from ..host import Caller, Host

_WHY = {copies.BY_HAND: "Manual", copies.BEFORE: "Before a restore", "": "Scheduled"}
# These stand in the start line as they are, and whoever may write any words there can start other things with them.
_FREE = frozenset(("text", "long", "list", "secret"))


def _part(objHost: Host) -> Games:
    """The part that looks after them."""
    if (objPart := objHost.objEngine.objFeatures.get("games")) is None:
        raise SiteError("Turn on Other games in the app first.")
    return objPart


def _find(objHost: Host, dicAsked: Asked) -> GameServer:
    """The server somebody asks about."""
    if (objServer := _part(objHost).dicServers.get(text_of(dicAsked, "id", 60))) is None:
        raise SiteError("That is not there any more.")
    return objServer


def _row(objServer: GameServer) -> dict[str, Any]:
    """One server. Its folder tells about this computer, so it stays here."""
    objTask, lstCopies, objGame = objServer.objTask, copies.all_in(objServer.kept), objServer.objGame
    return {
        "id": objServer.objOwn.strId,
        "name": objServer.objOwn.strName,
        "game": objGame.strName,
        "on": objServer.objRunner.running,
        "there": objServer.there,
        "state": objServer.state,
        "why": objServer.strProblem,
        "busy": (objTask.strDetail or objTask.strName) if objTask else "",
        "percent": objTask.dblPercent if objTask else None,
        "port": objServer.port,
        "players": objServer.players,
        "most": objServer.most,
        "names": objServer.names,
        "about": {
            objOne.strName: [
                objOne.strTeam,
                objOne.intPoints,
                objOne.intPing,
                objHis.known if (objHis := objServer.objLadder.of(objOne.strName)) else [],
            ]
            for objOne in (objServer.objNow.lstHere if objServer.objNow else ())
        },
        "saved": lstCopies[0].dblMadeAt if lstCopies else 0,
        "can": [strWhat for strWhat in ("say", "kick", "ban", "unban") if objGame.text(strWhat)],
        "banned": [list(tupOne) for tupOne in objServer.banned[:50]],
        "installs": objGame.installs,
        "mods": objServer.mods.possible,
    }


def look(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Every server."""
    return {"servers": [_row(objServer) for objServer in _part(objHost).dicServers.values()]}


def offered(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """The games that can be added here: those that need neither a folder nor an account."""
    _part(objHost)
    lstGames = [objGame for objGame in catalog.offered() if not objGame.needs_account]
    return {
        "games": [[objGame.strId, objGame.strName] for objGame in lstGames],
        "rules": sorted(RULES),
        "page": RULES_PAGE,
    }


def add(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Adds one, and gets it."""
    objPart, objGame = _part(objHost), catalog.of(text_of(dicAsked, "game", 80))
    if objGame is None or objGame.needs_account or objGame not in catalog.offered():
        raise SiteError("Add this game in the app.")
    try:
        objServer = objPart.add(objGame, text_of(dicAsked, "name", 60), "", blnAgreed=dicAsked.get("agreed") is True)
    except (LaunchError, OSError) as excError:
        raise SiteError(str(excError)) from excError
    objServer.update()
    objHost.note(objCaller, f"The server {objServer.objOwn.strName} was added")
    return {"said": "Installing"}


def _began(blnBegun: bool, strSaid: str) -> dict[str, str]:
    """What the page says at the beginning of something slow."""
    if not blnBegun:
        raise SiteError("Something else is still being done. Try again in a moment.")
    return {"said": strSaid}


def turn(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Starts one, ends it, or both."""
    objServer, strWhat = _find(objHost, dicAsked), text_of(dicAsked, "what", 20)
    dicDo: dict[str, tuple[Callable[[], bool], str]] = {
        "start": (lambda: objServer.want(True), "Starting"),
        "stop": (lambda: objServer.want(False), "Stopping"),
        "restart": (objServer.restart, "Restarting"),
        "update": (objServer.update, "Updating"),
        "copy": (lambda: objServer.begin("Backing up", objServer.copy_now), "Backing up"),
        "another": (lambda: _part(objHost).copy(objServer), "Copying"),
    }
    if strWhat not in dicDo:
        raise SiteError("Nothing was changed.")
    fncDo, strSaid = dicDo[strWhat]
    try:
        dicSaid = _began(fncDo(), strSaid)
    except LaunchError as excError:
        raise SiteError(str(excError)) from excError
    objHost.note(objCaller, f"{objServer.objOwn.strName}: {strSaid}")
    return dicSaid


def cancel(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Stops what is being done."""
    if (objTask := _find(objHost, dicAsked).objTask) is not None:
        objTask.cancel()
    return {"said": ""}


def console(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """What it said last, and buttons for its game."""
    objServer = _find(objHost, dicAsked)
    return {"lines": list(objServer.lstLines), "buttons": [list(tupOne) for tupOne in objServer.objGame.actions]}


def _talk(fncDo: Callable[[], object]) -> None:
    """Sends something to a server, and says why it did not get through."""
    try:
        fncDo()
    except (TalkError, LaunchError) as excError:
        raise SiteError(str(excError)) from excError


def tell(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Types a command."""
    objServer, strLine, lstSaid = _find(objHost, dicAsked), text_of(dicAsked, "text", 1000), list[str]()
    _talk(lambda: lstSaid.append(objServer.tell(strLine)))
    objHost.note(objCaller, f"{objServer.objOwn.strName}: {strLine.split(' ', 1)[0]}")
    return {"said": lstSaid[0]}


def act(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Says something to everybody, kicks or bans somebody, or lets them back in."""
    objServer, strWhat, strText = _find(objHost, dicAsked), text_of(dicAsked, "what", 20), text_of(dicAsked, "text", 300)
    if strWhat not in ("say", "kick", "ban", "unban"):
        raise SiteError("Nothing was changed.")
    strWhy = text_of(dicAsked, "why", 200)
    _talk(lambda: objServer.say(strText) if strWhat == "say" else objServer.act(strWhat, strText, strWhy))
    objHost.note(objCaller, f"{objServer.objOwn.strName}: {strWhat} {strText}")
    return {"said": "Done."}


# Settings


def _open_here(objGame: catalog.Game) -> list[catalog.Field]:
    """The settings that can be changed from afar."""
    strWords = f"{objGame.line} {' '.join(objGame.surroundings.values())}"
    return [
        objField
        for objField in objGame.shown
        if objField.strKind not in _FREE or not (objField.blnStart or f"{{{{{objField.strId}}}}}" in strWords)
    ]


def form(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """The settings of a game, with what they are now. A password is never told, only that there is one."""
    objServer = _find(objHost, dicAsked)
    dicNow, strTrouble = objServer.form()
    return {
        "trouble": strTrouble,
        "fields": [
            {
                "id": objField.strId,
                "name": objField.strName,
                "group": objField.strGroup,
                "help": objField.strHelp,
                "kind": objField.strKind,
                "unit": objField.strUnit,
                "low": objField.dblLow,
                "high": objField.dblHigh,
                "choices": [[strIs, strName or strIs] for strIs, strName in objField.tupChoices]
                if objField.strKind == "choice"
                else [],
                "is": objField.yes(dicNow[objField.strId])
                if objField.strKind == "yes"
                else ("" if objField.strKind == "secret" else dicNow[objField.strId]),
                "set": bool(dicNow[objField.strId]),
            }
            for objField in _open_here(objServer.objGame)
        ],
    }


def save(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Changes settings. Everything that is not open here is left out."""
    objServer, dicWanted = _find(objHost, dicAsked), dicAsked.get("settings")
    if not isinstance(dicWanted, dict):
        raise SiteError("Nothing was changed.")
    dicNew = {}
    for objField in _open_here(objServer.objGame):
        if objField.strId in dicWanted:
            varIs = dicWanted[objField.strId]
            strYes = objField.on if varIs is True else objField.off
            dicNew[objField.strId] = strYes if objField.strKind == "yes" else str(varIs)[:4000]
    if not dicNew:
        raise SiteError("Nothing was changed.")
    if strWhy := objServer.change(dicNew):
        raise SiteError(strWhy)
    objHost.note(objCaller, f"The settings of {objServer.objOwn.strName} were changed")
    return {"said": "Saved. It takes effect at the next restart." if objServer.objRunner.running else "Saved."}


# House rules


def rules(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Who may play and how, and what the app says in the game, in the same shape as the settings of a game."""
    objServer = _find(objHost, dicAsked)
    objOwn, lstFields = objServer.objOwn, []
    for objRule in (*houserules.RULES, *houserules.CARES):
        if objRule.strGroup == houserules.ASSISTANT and not (objServer.hears and objServer.objGame.text("say")):
            continue
        intLow, intHigh = (0, 0) if objRule.tupChoices else houserules.limits(objRule.strName)
        lstFields.append(
            {
                "id": objRule.strName,
                "name": objRule.strTitle,
                "group": objRule.strGroup,
                "help": objRule.strHelp or (f"0: {objRule.strZero}" if objRule.strZero else ""),
                "kind": "choice" if objRule.tupChoices else "number",
                "unit": objRule.strUnit,
                "low": intLow,
                "high": intHigh,
                "choices": [list(tupOne) for tupOne in objRule.tupChoices],
                "is": str(getattr(objOwn, objRule.strName)),
                "set": True,
            }
        )
    for objSaying in houserules.SAYINGS if objServer.objGame.text("say") else ():
        strUsual = houserules.usual(objSaying, objServer.objEngine.told(objSaying.strUsual))
        lstFields.append(
            {
                "id": f"say.{objSaying.strId}",
                "name": objSaying.strTitle,
                "group": houserules.MESSAGES,
                "help": strUsual,
                "kind": "long",
                "unit": "",
                "low": None,
                "high": None,
                "choices": [],
                "is": objOwn.dicSayings.get(objSaying.strId, ""),
                "set": True,
            }
        )
    return {"trouble": "", "fields": lstFields, "gaps": houserules.EVERYWHERE if objServer.objGame.text("say") else ""}


def rule(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Changes them. They count at once."""
    objServer, dicWanted = _find(objHost, dicAsked), dicAsked.get("settings")
    if not isinstance(dicWanted, dict) or not houserules.change(objServer.objOwn, dicWanted):
        raise SiteError("Nothing was changed.")
    objServer.objEngine.save_settings()
    objHost.note(objCaller, f"The rules of {objServer.objOwn.strName} were changed")
    return {"said": "Saved."}


# Backups


def copied(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Its backups."""
    return {
        "copies": [
            {
                "id": objCopy.pthFile.name,
                "at": objCopy.dblMadeAt,
                "why": _WHY.get(objCopy.strWhy, "Manual"),
                "size": objCopy.intSize,
            }
            for objCopy in copies.all_in(_find(objHost, dicAsked).kept)
        ]
    }


def restore(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Goes back to a backup. The world as it is now is backed up first."""
    objServer, strName = _find(objHost, dicAsked), text_of(dicAsked, "copy", 80)
    # Only a name from the list, so nothing else on this computer can be unpacked.
    objCopy = next((objOne for objOne in copies.all_in(objServer.kept) if objOne.pthFile.name == strName), None)
    if objCopy is None:
        raise SiteError("That backup is not there any more.")

    def work(objTask: Task) -> None:
        """The slow part."""
        objServer.put_back(objCopy, objTask)

    dicSaid = _began(objServer.begin("Restoring a backup", work), "Restoring a backup")
    objHost.note(objCaller, f"{objServer.objOwn.strName}: Restoring a backup")
    return dicSaid


def ranked(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Who plays how much and how well, the best ones first."""
    return {
        "ranking": [
            {
                "name": objOne.strName,
                "level": objOne.level,
                "rank": objOne.rank,
                "mmr": objOne.intXp,
                "known": objOne.known or [f"In-game rank {objOne.about}"],
                "played": objOne.dblPlayed,
                "wins": objOne.intWins,
                "rounds": objOne.intRounds,
            }
            for objOne in _find(objHost, dicAsked).objLadder.best()
        ]
    }


def _mods(objMods: Mods) -> list[Mod]:
    """The mods, and before them what loads them."""
    return [*((objMods.loader,) if objMods.loader else ()), *objMods.here()]


def modded(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Its mods. A mod is a program, so new ones only come from the app."""
    objMods = _find(objHost, dicAsked).mods
    lstMods = [{"name": objMod.strName, "on": objMod.blnOn, "size": objMod.intSize} for objMod in _mods(objMods)]
    return {"mods": lstMods, "missing": objMods.missing}


def turn_mod(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Turns one on or off for the next start."""
    objServer, strName, blnOn = _find(objHost, dicAsked), text_of(dicAsked, "mod", 200), dicAsked.get("on") is True
    objMod = next((objOne for objOne in _mods(objServer.mods) if objOne.strName == strName), None)
    if objMod is None:
        raise SiteError("That is not there any more.")
    try:
        objServer.mods.turn(objMod, blnOn)
    except OSError as excError:
        raise SiteError("Stop the server first.") from excError
    objHost.note(objCaller, f"{strName} turned {'on' if blnOn else 'off'}", objServer.objOwn.strName)
    return {"said": "It counts after the next start." if objServer.objRunner.running else "Saved."}


def _which(objHost: Host, _strServer: str, dicAsked: Asked) -> str:
    """Which server would go back to what, for the second person."""
    return f"Restore {text_of(dicAsked, 'copy', 80)} of {_find(objHost, dicAsked).objOwn.strName}"


ROUTES = (
    Route("GET", "/api/games", look, "games", "games"),
    Route("GET", "/api/games/offered", offered, "games", "games"),
    Route("GET", "/api/games/console", console, "games", "games"),
    Route("GET", "/api/games/form", form, "games", "games"),
    Route("GET", "/api/games/copies", copied, "games", "games"),
    Route("GET", "/api/games/mods", modded, "games", "games"),
    Route("GET", "/api/games/ranking", ranked, "games", "games"),
    Route("GET", "/api/games/rules", rules, "games", "games"),
    Route("POST", "/api/games/mod", turn_mod, "games", "games"),
    Route("POST", "/api/games/add", add, "games", "games"),
    Route("POST", "/api/games/turn", turn, "games", "games"),
    Route("POST", "/api/games/cancel", cancel, "games", "games"),
    Route("POST", "/api/games/tell", tell, "games", "games"),
    Route("POST", "/api/games/act", act, "games", "games"),
    Route("POST", "/api/games/save", save, "games", "games"),
    Route("POST", "/api/games/rule", rule, "games", "games"),
    Route("POST", "/api/games/restore", restore, "games", "games", blnProof=True, fncSecond=_which),
)
