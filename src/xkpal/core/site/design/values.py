"""The live values on the website: how the server is doing, who plays, the best players, the map, the settings and more.

Every element of the group Palworld has a function here. Only what is really on a page is ever worked out, and each value
is kept for a few seconds, so a thousand visitors cost the game no more than one.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import Counter
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ... import actions, catalog, online, schedule
from ...download import DownloadError, fetch_json
from ...engine import Link
from ...games import server as gameserver
from ...rest import Actor, RestError, map_position
from ..answers.world import CLOSED

if TYPE_CHECKING:
    from ...engine import Engine

logApp = logging.getLogger(__name__)

type With = dict[str, Any]

# How many seconds each value is kept. The map and Discord take longer to answer, and change less.
KEPT = {"map": 15.0, "guilds": 15.0, "discord": 120.0, "mods": 60.0, "settings": 20.0}
USUAL = 4.0
QUIET = 90.0  # Seconds after the last visitor until the game is not asked for its players anymore.
NAMES_FROM = ("status", "players")
DISCORD = "https://discord.com/api/guilds/{}/widget.json"


def in_words(objEngine: Engine) -> list[str]:
    """The world settings that are not the usual ones, each in a few words. None of them holds a password or an address."""
    if (objWorld := objEngine.objWorld) is None:
        return []
    dicValues, dicUsual = objWorld.raw(blnIncludeWaiting=False), objWorld.defaults()
    lstAll = []
    for strKey, objSetting in catalog.BY_KEY.items():
        strUsual = dicUsual.get(strKey, objSetting.strDefault)
        if strKey in CLOSED or dicValues.get(strKey, strUsual) == strUsual:
            continue
        varValue = catalog.to_python(objSetting, dicValues[strKey])
        varValue = round(varValue, 3) if isinstance(varValue, float) else varValue
        lstAll.append(f"{objSetting.strLabel}: {varValue} {objSetting.strUnit}".strip())
    return lstAll


class Values:
    """Works out the live values, and remembers them for a moment."""

    def __init__(self, objEngine: Engine) -> None:
        """Nothing is known yet."""
        self._objEngine = objEngine
        self._lckGuard = threading.Lock()
        self._dicKept: dict[str, tuple[float, Any]] = {}
        self._dicLocks: dict[str, threading.Lock] = {}
        self._dblAsked = 0.0
        self._blnWatching = False

    def of_page(self, dicPage: dict[str, Any]) -> dict[str, Any]:
        """The values for every live element on a page, by its ID."""
        lstLive = [dicOne for dicOne in dicPage["blocks"] if dicOne["kind"] in MAKERS]
        if any(dicOne["kind"] in NAMES_FROM for dicOne in lstLive):
            self._dblAsked = time.monotonic()
            self._watch(True)
        return {dicOne["id"]: self.of(dicOne["kind"], dicOne["with"]) for dicOne in lstLive}

    def rest(self) -> None:
        """Stops asking the game for its players once nobody has looked for a while."""
        if self._blnWatching and time.monotonic() - self._dblAsked > QUIET:
            self._watch(False)

    def _watch(self, blnWanted: bool) -> None:
        """Asks the game for its players, or stops."""
        if self._blnWatching != blnWanted:
            self._blnWatching = blnWanted
            self._objEngine.watch_players("website", blnWanted)

    def end(self) -> None:
        """The site closes."""
        self._watch(False)

    def of(self, strKind: str, dicWith: With) -> Any:
        """The value of one element. Two visitors who ask at once wait for the same answer."""
        strKey = f"{strKind} {sorted((strName, str(varOne)) for strName, varOne in dicWith.items())}"
        with self._lckGuard:
            if len(self._dicKept) > 500:
                self._dicKept.clear()
            lckOne = self._dicLocks.setdefault(strKind, threading.Lock())
        with lckOne:
            tupKept = self._dicKept.get(strKey)
            if tupKept and time.monotonic() - tupKept[0] < KEPT.get(strKind, USUAL):
                return tupKept[1]
            try:
                varValue = MAKERS[strKind](self, dicWith)
            except Exception:
                # One element that cannot be worked out never takes the page with it.
                logApp.warning("Could not work out %s for the website", strKind, exc_info=True)
                varValue = None
            self._dicKept[strKey] = time.monotonic(), varValue
            return varValue

    # The server

    def _status(self, dicWith: With) -> dict[str, Any]:
        """If the server is up and how many people play."""
        objNow = self._objEngine.objSnapshot
        objInfo, objMetrics = objNow.objInfo, objNow.objMetrics
        blnUp = objNow.enmLink is Link.READY
        return {
            "up": blnUp,
            "asleep": objNow.blnAsleep,
            "state": str(objNow.enmState),
            "words": "Asleep" if objNow.blnAsleep else actions.LABELS.get(objNow.enmState, "Offline"),
            "name": objInfo.strName if objInfo else "",
            "version": objInfo.strVersion if objInfo else "",
            "players": objMetrics.intPlayers if objMetrics and blnUp else 0,
            "most": objMetrics.intMaxPlayers if objMetrics else 0,
            "names": self._players(dicWith) if dicWith.get("names") else None,
        }

    def _facts(self, dicWith: With) -> dict[str, Any]:
        """The numbers somebody chose. Times are given as moments, so the browser can count along."""
        objNow = self._objEngine.objSnapshot
        objInfo, objMetrics = objNow.objInfo, objNow.objMetrics
        dicAll = {
            "players": [objMetrics.intPlayers, objMetrics.intMaxPlayers] if objMetrics else None,
            "day": objMetrics.intDays if objMetrics else None,
            "bases": objMetrics.intBases if objMetrics else None,
            "speed": objMetrics.intFps if objMetrics else None,
            "uptime": objNow.dblStartedAt,
            "restart": objNow.dblRestartAt,
            "backup": objNow.dblBackupAt,
            "version": objInfo.strVersion if objInfo else None,
        }
        return {strKey: dicAll[strKey] for strKey in dicWith.get("keys", []) if strKey in dicAll}

    def _players(self, _dicWith: With) -> list[dict[str, Any]] | None:
        """Who plays now, or None until the game has answered. Only the name and the level leave this computer."""
        objNow = self._objEngine.objSnapshot
        if objNow.enmLink is Link.READY and objNow.tupPlayers is None:
            return None
        return [{"name": objOne.strName, "level": objOne.intLevel} for objOne in objNow.tupPlayers or ()]

    def _best(self, dicWith: With) -> list[dict[str, Any]] | None:
        """The best players, from the app's own history. None while that is off."""
        objLog = self._objEngine.objFeatures.get("player_log")
        if objLog is None:
            return None
        blnTime = dicWith.get("order") == "time"
        lstVisitors = sorted(
            # After a new season has begun, whoever has not been here yet has no level.
            [objOne for objOne in objLog.dicVisitors.values() if blnTime or objOne.intLevel],
            key=lambda objOne: (objOne.dblSeconds, objOne.intLevel) if blnTime else (objOne.intLevel, objOne.dblSeconds),
            reverse=True,
        )
        return [
            {"name": objOne.strName, "level": objOne.intLevel, "seconds": round(objOne.dblSeconds)}
            for objOne in lstVisitors[: dicWith.get("most", 10)]
        ]

    def _seasons(self, dicWith: With) -> list[dict[str, Any]]:
        """The seasons that are over, the last one first, each with its best players and its best guild."""
        return [
            {
                "name": objOne.strName,
                "ended": objOne.dblEnded,
                "players": [
                    {"name": dicOne["name"], "level": dicOne["level"]}
                    for dicOne in objOne.lstPlayers[: dicWith.get("most", 3)]
                ],
                "guild": objOne.lstGuilds[0]["name"] if objOne.lstGuilds else "",
            }
            for objOne in self._objEngine.objSeasons.lstPast[:20]
        ]

    def _uptime(self, dicWith: With) -> dict[str, Any]:
        """The time online of the last days, and when the server closes for work. Why it broke stays here."""
        objNow = self._objEngine.objSnapshot
        lstDays = self._objEngine.objOnline.lately(dicWith.get("most", 30))
        dicSum = {strName: sum(dicDay[strName] for dicDay in lstDays) for strName in online.TIMES}
        lstPlans = [
            {"at": dblAt, "what": schedule.TITLES[strDo]}
            for dblAt, strDo, _strWords in objNow.tupPlans
            if strDo in schedule.CLOSING
        ]
        if objNow.dblRestartAt and not any(dicOne["at"] == objNow.dblRestartAt for dicOne in lstPlans):
            lstPlans.append({"at": objNow.dblRestartAt, "what": schedule.TITLES["restart"]})
        return {
            "now": objNow.enmLink is Link.READY,
            "broken": self._objEngine.objOnline.strNow == online.BROKEN,
            "days": [{strName: dicDay[strName] for strName in ("day", *online.TIMES)} for dicDay in lstDays],
            "share": online.share(dicSum),
            "plans": sorted(lstPlans, key=lambda dicOne: dicOne["at"])[:5] if dicWith.get("plans", True) else [],
        }

    # The map

    def _actors(self) -> list[Actor] | None:
        """Players and bases with their places. None when the server does not tell."""
        tupKept = self._dicKept.get("actors")
        if tupKept and time.monotonic() - tupKept[0] < KEPT["map"]:
            return tupKept[1]
        lstActors = None
        if self._objEngine.objSnapshot.enmLink is Link.READY:
            try:
                lstAll = self._objEngine.client().world_actors()
                lstActors = [objOne for objOne in lstAll if objOne.strKind in ("Player", "PalBox")]
            except RestError:
                lstActors = None
        self._dicKept["actors"] = time.monotonic(), lstActors
        return lstActors

    def _guilds(self, dicWith: With) -> list[dict[str, Any]] | None:
        """The guilds with the most bases."""
        if (lstActors := self._actors()) is None:
            return None
        dicBases = Counter(objOne.strGuild for objOne in lstActors if objOne.strKind == "PalBox" and objOne.strGuild)
        dicHere = Counter(objOne.strGuild for objOne in lstActors if objOne.strKind == "Player" and objOne.strGuild)
        lstNames = sorted({*dicBases, *dicHere}, key=lambda strOne: (-dicBases[strOne], -dicHere[strOne], strOne.casefold()))
        return [
            {"name": strOne, "bases": dicBases[strOne], "online": dicHere[strOne]}
            for strOne in lstNames[: dicWith.get("most", 10)]
        ]

    def _map(self, dicWith: With) -> dict[str, Any] | None:
        """Where the bases are, and the players when that is wanted."""
        if (lstActors := self._actors()) is None:
            return None
        lstSpots = []
        for objOne in lstActors:
            blnPlayer = objOne.strKind == "Player"
            if not dicWith.get("people" if blnPlayer else "bases"):
                continue
            intX, intY = map_position(objOne.dblX, objOne.dblY)
            strName = (objOne.strName if dicWith.get("names") else "") if blnPlayer else objOne.strGuild
            lstSpots.append({"player": blnPlayer, "name": strName, "x": intX, "y": intY})
        return {"spots": lstSpots}

    # The world

    def _settings(self, dicWith: With) -> list[dict[str, Any]] | None:
        """The world settings somebody chose, never one that could hold a password or an address."""
        if (objWorld := self._objEngine.objWorld) is None:
            return None
        dicValues, dicUsual = objWorld.raw(blnIncludeWaiting=False), objWorld.defaults()
        lstRows = []
        for strKey in dicWith.get("keys", []):
            objSetting = catalog.BY_KEY.get(strKey)
            if objSetting is None or strKey in CLOSED:
                continue
            strRaw = dicValues.get(strKey, dicUsual.get(strKey, objSetting.strDefault))
            varValue = catalog.to_python(objSetting, strRaw)
            if objSetting.enmType is catalog.Type.CHOICE:
                varValue = dict(objSetting.tupChoices).get(str(varValue), varValue)
            lstRows.append(
                {
                    "label": objSetting.strLabel,
                    "type": str(objSetting.enmType),
                    "value": round(varValue, 3) if isinstance(varValue, float) else varValue,
                    "unit": objSetting.strUnit,
                }
            )
        return lstRows

    def _mods(self, _dicWith: With) -> list[dict[str, str]] | None:
        """The mods that are on, each with the page where a player gets it. The files themselves belong to their authors."""
        if self._objEngine.objLayout is None:
            return None
        lstOn = [objOne for objOne in self._objEngine.shown_mods() if objOne.on and objOne.can_switch]
        return [
            {
                "name": objOne.strName,
                "version": objOne.strVersion,
                "page": objOne.objKept.strPage if objOne.objKept and objOne.objKept.strPage.startswith("https://") else "",
            }
            for objOne in lstOn[:200]
        ]

    # Other games

    def _games(self, dicWith: With) -> list[dict[str, Any]]:
        """The servers of other games that players can join now. One that is off stays unseen."""
        objPart = self._objEngine.objFeatures.get("games")
        lstOpen = [
            objServer
            for objServer in (objPart.dicServers.values() if objPart is not None else ())
            if objServer.state in (gameserver.ON, gameserver.ASLEEP)
        ]
        return [
            {
                "name": objServer.objOwn.strName,
                "game": objServer.objGame.strName,
                "up": objServer.state == gameserver.ON,
                "map": objServer.objNow.strMap if objServer.objNow else "",
                "port": objServer.port,
                "players": objServer.players,
                "most": objServer.most,
                "names": [
                    [strName, objHis.intRank if (objHis := objServer.objLadder.of(strName)) else 0]
                    for strName in objServer.names[:100]
                ]
                if dicWith.get("names")
                else [],
            }
            for objServer in lstOpen
        ]

    # Discord

    def _discord(self, dicWith: With) -> dict[str, Any] | None:
        """Who is on the Discord server, when its owner turned that on there. The browser never has to ask Discord itself."""
        strId = dicWith.get("server", "")
        if not strId.isdecimal() or not 15 <= len(strId) <= 22:
            return None
        try:
            varSaid = fetch_json(DISCORD.format(strId), intLimit=512 * 1024, dblTimeout=8)
        except DownloadError:
            return None
        if not isinstance(varSaid, dict):
            return None
        lstPeople = [dicOne for dicOne in varSaid.get("members", []) if isinstance(dicOne, dict)]
        return {
            "name": str(varSaid.get("name", ""))[:100],
            "online": int(varSaid.get("presence_count") or len(lstPeople)),
            "people": [str(dicOne.get("username", ""))[:40] for dicOne in lstPeople[:12]],
        }


MAKERS: dict[str, Callable[[Values, With], Any]] = {
    "status": Values._status,
    "facts": Values._facts,
    "players": Values._players,
    "best": Values._best,
    "guilds": Values._guilds,
    "seasons": Values._seasons,
    "uptime": Values._uptime,
    "map": Values._map,
    "settings": Values._settings,
    "mods": Values._mods,
    "games": Values._games,
    "discord": Values._discord,
}
