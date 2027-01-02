"""The server itself: how it is doing, who plays, what was written down, and everything that can be asked of it."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from itertools import islice
from typing import TYPE_CHECKING, Any

from .... import __version__
from ... import actions, eventfile, sizing
from ...engine import Engine, Snapshot
from ...events import Event, Kind
from ...metrics import pieces
from ...rest import Player
from ...settings import PlanLimits, from_dict
from ...tasks import Task
from ..acting import Acting
from ..people import SiteError
from . import Asked, Route, number_of, text_of

if TYPE_CHECKING:
    from ...access import Person
    from ..host import Caller, Host


def state_row(objEngine: Engine, objNow: Snapshot) -> dict[str, Any]:
    """The server at one moment, for the pages."""
    objInfo, objMetrics, objTask = objNow.objInfo, objNow.objMetrics, objNow.objTask
    strNewer = getattr(objEngine.objFeatures.get("server_updates"), "available", "")
    objVerdict = objEngine.verdict_on(strNewer) if strNewer else None
    return {
        "state": str(objNow.enmState),
        # A folder is chosen, so a server can be installed there with one press.
        "ready": objEngine.objLayout is not None,
        "words": actions.LABELS.get(objNow.enmState, "Away"),
        "asleep": objNow.blnAsleep,
        "running": objNow.running,
        "link": str(objNow.enmLink),
        "since": objNow.dblStartedAt,
        "silent": objNow.dblSilentSince,
        "broke": objEngine.objOnline.last_break,
        "name": objInfo.strName if objInfo else "",
        "version": objInfo.strVersion if objInfo else "",
        "about": objInfo.strDescription if objInfo else "",
        "cpu": round(objNow.dblCpu, 1),
        "memory": objNow.intMemory,
        "players": objMetrics.intPlayers if objMetrics else 0,
        "most": objMetrics.intMaxPlayers if objMetrics else 0,
        "frames": objMetrics.intFps if objMetrics else 0,
        "day": objMetrics.intDays if objMetrics else 0,
        "bases": objMetrics.intBases if objMetrics else 0,
        "restart": objNow.dblRestartAt,
        "backup": objNow.dblBackupAt,
        "waiting": objNow.intSettingsWaiting,
        "newer": bool(strNewer),
        "tested": {"good": objVerdict.blnGood, "words": objVerdict.words} if objVerdict else None,
        "testable": objEngine.can_try,
        "ended": {"number": objEngine.objEnded.intNumber, "problem": objEngine.objEnded.strProblem},
        "app": __version__,
        "paused": objEngine.settings.objServer.strHeld,
        "plan": objEngine.objAllowance.row(),
        "edit": objEngine.edit_mark,
        "job": {
            "name": objTask.strName,
            "detail": objTask.strDetail,
            "percent": objTask.dblPercent,
            "cancel": objTask.blnCanCancel,
        }
        if objTask
        else None,
    }


MOST_GUESTS = 1000


def player_row(objPlayer: Player) -> dict[str, Any]:
    """One player. The address stays here, because nobody on a website needs it."""
    return {
        "id": objPlayer.strUserId,
        "name": objPlayer.strName,
        "level": objPlayer.intLevel,
        "ping": round(objPlayer.dblPing),
        "buildings": objPlayer.intBuildings,
    }


def may_see(objEvent: Event, objPerson: Person) -> bool:
    """Says if an event is for somebody. Who signs in and from where is only for people who manage accounts."""
    return objPerson.may("people" if objEvent.strKind in (Kind.PERSON, Kind.SIGN_IN) else "events")


def event_row(objEvent: Event, objPerson: Person) -> dict[str, Any]:
    """One line of the event log. What a setting was changed to is only for people who may change settings."""
    blnShown = objEvent.strKind not in (Kind.SETTING, Kind.PAUSED) or objPerson.may("settings")
    return {
        "at": objEvent.dblAt,
        "kind": objEvent.strKind,
        "level": objEvent.strLevel,
        "title": objEvent.strTitle,
        "detail": objEvent.strDetail if blnShown else "",
        "by": objEvent.strBy,
        "picture": objEvent.strPicture,
    }


def state(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """How the server is doing now."""
    return state_row(objHost.objEngine, objHost.objEngine.objSnapshot)


def graph(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> list[list[float]]:
    """The last hours or days: when, processor, memory, players, frames, and a 1 where a pause was just before."""
    objMetrics = objHost.objEngine.objMetrics
    lstSamples = objMetrics.week() if text_of(dicAsked, "days", 1) == "7" else objMetrics.samples()
    return [
        [
            round(objOne.dblAt),
            round(objOne.dblCpu, 1),
            objOne.intMemory,
            objOne.intPlayers,
            objOne.intFps,
            int(intPiece > 0 and intIndex == 0),
        ]
        for intPiece, lstPiece in enumerate(pieces(lstSamples, 400))
        for intIndex, objOne in enumerate(lstPiece)
    ]


def act(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Does one of the things in the list of actions, which knows itself what right each takes."""
    varWith = dicAsked.get("with")
    strId = text_of(dicAsked, "action", 40)
    # Typing commands belongs to a page the host can hide.
    if strId == "command" and "console" in objHost.options.lstHidden:
        raise SiteError("The console is turned off on this site.")
    varResult = actions.perform(objHost.objEngine, objCaller.objPerson, strId, varWith if isinstance(varWith, dict) else {})
    return {"said": actions.answer(actions.BY_ID[strId], varResult), "job": isinstance(varResult, Task)}


def players(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Who plays now, and who was here before when the app remembers that."""
    objEngine = objHost.objEngine
    tupNow = objEngine.objSnapshot.tupPlayers
    if tupNow is None and actions.ready(objEngine):
        tupNow = tuple(objEngine.client().players())
    objLog = objEngine.objFeatures.get("player_log")
    lstPast = (
        sorted(objLog.dicVisitors.items(), key=lambda tupOne: tupOne[1].dblLastSeen, reverse=True)[:200] if objLog else []
    )
    return {
        "now": [player_row(objPlayer) for objPlayer in tupNow or ()],
        "bring": objEngine.can_bring,
        "clear": objEngine.can_clear,
        "past": [
            {
                "id": strId,
                "name": objOne.strName,
                "level": objOne.intLevel,
                "seconds": round(objOne.dblSeconds),
                "last": objOne.dblLastSeen,
            }
            for strId, objOne in lstPast
        ],
    }


def bans(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> list[dict[str, Any]]:
    """Who may not join, and until when."""
    dicTimed = objHost.objEngine.settings.dicTimedBans
    return [{"id": strId, "until": dicTimed.get(strId)} for strId in objHost.objEngine.banned()]


def _player_id(dicAsked: Asked) -> str:
    """The ID of a player somebody typed."""
    strId = "".join(text_of(dicAsked, "id", 80).split())
    if not strId.replace("_", "").isalnum() or not strId.isascii():
        raise SiteError("An ID looks like steam_76561198000000000.")
    return strId


def guests(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Who is invited, and if only they may join."""
    dicAllowed = objHost.objEngine.settings.objGuests.dicAllowed
    return {
        "on": objHost.objEngine.objFeatures.is_on("guests"),
        "players": [{"id": strId, "name": strName} for strId, strName in dicAllowed.items()],
    }


def turn_guests(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Lets only invited players in, or everybody."""
    blnOn = dicAsked.get("on") is True
    objHost.objEngine.settings.dicFeatures["guests"] = blnOn
    objHost.objEngine.save_settings()
    objHost.note(
        objCaller, "Only invited players can join" if blnOn else "Everybody can join", strKind=Kind.PLAYER_MODERATED
    )


def invite(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Puts a player on the list."""
    strId, strName = _player_id(dicAsked), " ".join(text_of(dicAsked, "name", 60).split())
    if len(objHost.objEngine.settings.objGuests.dicAllowed) >= MOST_GUESTS:
        raise SiteError("The list is full.")
    objHost.do(objCaller, lambda: objHost.objEngine.invite(strId, strName))
    objHost.note(objCaller, f"{strName or strId} is invited.", strKind=Kind.PLAYER_MODERATED)


def uninvite(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Takes a player off the list."""
    strId = _player_id(dicAsked)
    strName = objHost.objEngine.settings.objGuests.dicAllowed.get(strId, "")
    objHost.do(objCaller, lambda: objHost.objEngine.uninvite(strId))
    objHost.note(objCaller, f"{strName or strId} is not invited any more", strKind=Kind.PLAYER_MODERATED)


def ban_id(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Bans somebody who is not online."""
    strId = _player_id(dicAsked)
    dblHours = min(8760.0, max(0.0, number_of(dicAsked, "hours")))
    strReason, strName = text_of(dicAsked, "reason", 200), text_of(dicAsked, "name", 60)
    objHost.do(objCaller, lambda: objHost.objEngine.ban_id(strId, strReason, dblHours, strName=strName))
    return {"said": f"{strName or strId} was banned."}


def _seen(objHost: Host, objCaller: Caller, dicAsked: Asked) -> Iterator[Event]:
    """The events this person may see and looks for, the newest first."""
    strLook = text_of(dicAsked, "find", 80).casefold()
    dblBefore = number_of(dicAsked, "before") or 1e15
    for objEvent in reversed(objHost.objEngine.objHistory.recent()):
        if objEvent.dblAt >= dblBefore or not may_see(objEvent, objCaller.objPerson):
            continue
        # The search looks at the finished line, so it cannot find out what is not shown.
        objShown = replace(objEvent, strDetail=event_row(objEvent, objCaller.objPerson)["detail"])
        if not strLook or strLook in f"{objShown.strTitle}\n{objShown.strDetail}\n{objShown.strBy}".casefold():
            yield objShown


def events(objHost: Host, objCaller: Caller, dicAsked: Asked) -> list[dict[str, Any]]:
    """The event log, the newest first."""
    return [event_row(objEvent, objCaller.objPerson) for objEvent in islice(_seen(objHost, objCaller, dicAsked), 200)]


def events_text(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """The same as a text to keep, the oldest first."""
    lstEvents = list(_seen(objHost, objCaller, dicAsked))[::-1]
    return {"text": eventfile.written(lstEvents, objHost.objEngine.server_name, objHost.objEngine.event_design)}


def _only_owner(objCaller: Caller) -> None:
    """Stops here when somebody asks who is not the owner or one of the owner's managers."""
    if isinstance(objCaller.objMember, Acting) or objCaller.objMember.strCustomer:
        raise SiteError("Only the owner can do this.")


def allow(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Sets what the plan of this server allows."""
    _only_owner(objCaller)
    objHost.objEngine.objAllowance.change(from_dict(PlanLimits, dicAsked))


def hold(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Pauses the server, or ends that. Only the owner and the owner's managers can do this, never one of their people."""
    _only_owner(objCaller)
    strWhy = " ".join(text_of(dicAsked, "why", 200).split())
    blnStart = dicAsked.get("start") is not False
    objHost.do(objCaller, lambda: objHost.objEngine.hold(strWhy, blnStart=blnStart) and None)


def room(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, int | None]:
    """How many more servers the computer of this server could carry."""
    objEngine = objHost.objEngine
    return {"more": None if objEngine.distant else sizing.room_left(objEngine)}


ROUTES = (
    Route("GET", "/api/room", room, "update"),
    Route("POST", "/api/hold", hold, "power", blnProof=True),
    Route("POST", "/api/allow", allow, "power", blnProof=True),
    Route("GET", "/api/state", state, "view"),
    Route("GET", "/api/graph", graph, "view", "overview"),
    # What each action needs is checked by the action itself.
    Route("POST", "/api/act", act),
    Route("GET", "/api/players", players, "view", "players"),
    Route("GET", "/api/bans", bans, "ban", "players"),
    Route("POST", "/api/bans/add", ban_id, "ban", "players"),
    Route("GET", "/api/guests", guests, "ban", "players"),
    Route("POST", "/api/guests/on", turn_guests, "ban", "players"),
    Route("POST", "/api/guests/add", invite, "ban", "players"),
    Route("POST", "/api/guests/remove", uninvite, "ban", "players"),
    Route("GET", "/api/events", events, "events", "events"),
    Route("GET", "/api/events/text", events_text, "events", "events"),
)
