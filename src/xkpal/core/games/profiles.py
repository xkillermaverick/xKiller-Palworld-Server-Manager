"""What is known elsewhere about somebody who plays here: hours in the game, kills for each death, and a rank.

Most games write the Steam account of whoever joins into their log. Steam answers for every game that keeps statistics
there, and FACEIT has a level for Counter-Strike 2. Both want a free key of the host, and without one nobody is asked.
Some servers tell the level of a character themselves. Players on a console or from another shop are recognized by their
account, but Microsoft, Sony, Epic and Activision give nothing out about them, so nothing is known then.

Only numbers of the very game a server runs count for a rank there (``Profile.begin``). What somebody plays most besides
it is shown, and changes nothing.

It costs next to nothing: only people who are here, one question after the other, and never the same within three days.
Only these few numbers are kept. Names, friends, countries and pictures are not asked for.
"""

from __future__ import annotations

import contextlib
import logging
import math
import re
import threading
import time
import urllib.error
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from ..download import DownloadError, fetch_json
from ..files import from_row, read_json, to_row, write_json
from .catalog import Game

logApp = logging.getLogger(__name__)

NOTHING = "N/A"
STEAM_KEY, FACEIT_KEY = "steam_key", "faceit_key"
STEAM_PAGE, FACEIT_PAGE = "https://steamcommunity.com/dev/apikey", "https://developers.faceit.com/"
_STEAM, _FACEIT = "https://api.steampowered.com", "https://open.faceit.com/data/v4/players"
# The games FACEIT has a level for, by their number on Steam.
_ON_FACEIT = {730: "cs2"}
# Here the number on Steam belongs to something else: a collection of several games, the game an add-on is made for, or
# the part of a game without other players. Hours there say nothing about this one.
ELSEWHERE = {
    "halo3-project-reclaimer",
    "doom2",
    "fivem",
    "fivem-enhanced",
    "ragemp",
    "redm",
    "gta-connected",
    "mta-sa",
    "open-mp",
    "sa-mp",
    "beammp",
    "kissmp",
    "tes3mp",
    "skyrim-together-reborn",
    "rimworld-together",
    "open-world",
    "hollow-knight-mp",
    "mount-and-blade2-coop",
    "pre-fortress2",
    "call-of-dutybo1",
    "call-of-dutybo2",
}
# What the statistics call kills and deaths. Every game chooses its own words, and where it has others nothing is known.
_KILLS, _DEATHS = ("total_kills", "kills", "kill_player"), ("total_deaths", "deaths")
# The commands that tell the level of somebody's character, and how the answer looks.
LEVELS = {
    "minecraft-java": ("experience query {0} levels", r"{0} has (\d+) experience levels"),
    "seven-days-to-die": ("listplayers", r"id=\d+, {0}, pos=.*\blevel=(\d+)"),
}
# Nobody begins higher, whatever is known about them: hours are no skill, and an old tool can make up a rank.
HIGHEST = 30
_FRESH, _KEPT, _MOST = 3 * 86400, 90 * 86400, 5000
_BETWEEN, _PAUSE, _KEY_PAUSE = 1.0, 900, 3600
# What a game with players from everywhere writes about where somebody comes from.
_FROM = (
    ("Xbox", re.compile(r"\bXbox\w*|\bXSX\b|\bXB1\b", re.IGNORECASE)),
    ("PlayStation", re.compile(r"\bPS[45N]\b|\bPlayStation\w*", re.IGNORECASE)),
    ("Nintendo Switch", re.compile(r"\bNintendo\w*|\bNSW\b", re.IGNORECASE)),
    ("PC (Microsoft Store)", re.compile(r"\bWinGDK\b|\bWinGRTS\b|\bMSStore\b", re.IGNORECASE)),
    ("PC (Epic Games)", re.compile(r"\bEpic(Games)?\b", re.IGNORECASE)),
    ("PC (Steam)", re.compile(r"\bSteam\w*", re.IGNORECASE)),
)
# Steam counts its accounts from here.
_FIRST = 76561197960265728


@dataclass(slots=True)
class Profile:
    """What is known about somebody in one game. Nothing and 0 mean that it is not."""

    # As people know it, such as "12", "FACEIT 7" or "Level 30", and what it is from 1 to 50 where it says something.
    strShown: str = ""
    intRank: int = 0
    intHours: int = 0
    # Kills for each death.
    dblKills: float = 0.0
    dblAt: float = 0.0
    # The label for what somebody plays on. It comes from the line of the log and is not kept here.
    strFrom: str = ""
    # The other games somebody plays most, with the hours. Only to be shown.
    strOther: str = ""

    @property
    def begin(self) -> int:
        """The rank somebody new begins with here, only from numbers of this game. 0: nobody can say."""
        if self.intRank:
            return min(self.intRank, HIGHEST)
        if not self.intHours:
            return 0
        dblSkill = min(max(self.dblKills, 0.6), 1.6) if self.dblKills else 1.0
        return min(max(round(2 * math.log2(1 + self.intHours / 10) * dblSkill), 1), HIGHEST)


def steam_of(strLine: str) -> str:
    """The Steam account in a line, as the 17 digits of today. Nothing when there is none, or more than one."""
    setAll = set(re.findall(r"(?<!\d)7656119\d{10}(?!\d)", strLine))
    setAll |= {str(_FIRST + int(strOne)) for strOne in re.findall(r"\[U:1:(\d{1,10})\]", strLine)}
    setAll |= {
        str(_FIRST + 2 * int(strHigh) + int(strLow))
        for strLow, strHigh in re.findall(r"\bSTEAM_[0-5]:([01]):(\d{1,10})\b", strLine)
    }
    return setAll.pop() if len(setAll) == 1 else ""


def proven(strUserId: str, strBefore: str) -> str:
    """The Steam account of whoever wrote a message, as the lists of people have it: ``steam_7656...``, or nothing.

    Only what the game wrote at its place counts, and only when nothing else before the message looks like an account.
    Otherwise a name or a message could speak for somebody else.
    """
    strSteam = steam_of(strUserId)
    return f"steam_{strSteam}" if strSteam and strSteam == steam_of(strBefore) else ""


def from_of(strLine: str, strName: str) -> str:
    """On what somebody plays, when the line says it outside of the name.

    The number of an Xbox account is no sign of it: in Minecraft everybody has one, also on a phone.
    """
    if steam_of(strLine):
        return "PC (Steam)"
    strRest = strLine.replace(strName, " ") if strName else strLine
    return next((strIs for strIs, objSays in _FROM if objSays.search(strRest)), "")


def app_of(objGame: Game) -> int:
    """The number of the game itself on Steam, not that of its server. 0: it has none of its own."""
    return 0 if objGame.strId in ELSEWHERE else objGame.number("play")


class Profiles:
    """Asks for them in the background, and remembers."""

    def __init__(self, pthFile: Path, fncKey: Callable[[str], str], fncRun: Callable[[Callable[[], None]], Any]) -> None:
        """``fncKey`` gives a saved key by its name, and ``fncRun`` does something beside everything else."""
        self._pthFile, self._fncKey, self._fncRun = pthFile, fncKey, fncRun
        self._lckAll = threading.Lock()
        self._lstWaiting: list[tuple[int, str]] = []
        self._blnAsks = False
        self._dblPause = 0.0
        # What the host has to do something about.
        self.strProblem = ""
        self._dicAll: dict[str, Profile] = {}
        varAll = read_json(pthFile)
        for strKey, varRow in varAll.items() if isinstance(varAll, dict) else ():
            with contextlib.suppress(AttributeError, TypeError, ValueError):
                objOne = from_row(Profile, varRow)
                if time.time() - _KEPT < float(objOne.dblAt) <= time.time():
                    self._dicAll[strKey] = objOne

    def of(self, intGame: int, strSteam: str) -> Profile | None:
        """What is known already. What is missing or old is asked for, but nobody waits for it."""
        if not strSteam:
            return None
        objKnown = self._dicAll.get(f"{intGame}:{strSteam}")
        if objKnown is None or time.time() - objKnown.dblAt > _FRESH:
            self._want(intGame, strSteam)
        return objKnown

    def _want(self, intGame: int, strSteam: str) -> None:
        """Puts somebody on the list. One job asks for all of them, one after the other."""
        with self._lckAll:
            if time.time() < self._dblPause or (intGame, strSteam) in self._lstWaiting or len(self._lstWaiting) >= 200:
                return
            if not (self._fncKey(STEAM_KEY) or (intGame in _ON_FACEIT and self._fncKey(FACEIT_KEY))):
                return
            self._lstWaiting.append((intGame, strSteam))
            if self._blnAsks:
                return
            self._blnAsks = True
        self._fncRun(self._ask_all)

    def _ask_all(self) -> None:
        """Until nobody is left on the list."""
        while True:
            with self._lckAll:
                if not self._lstWaiting or time.time() < self._dblPause:
                    self._lstWaiting.clear()
                    self._blnAsks = False
                    return
                intGame, strSteam = self._lstWaiting[0]
            try:
                objNew = self._ask(intGame, strSteam)
                objNew.dblAt, self.strProblem = time.time(), ""
                self._keep(f"{intGame}:{strSteam}", objNew)
            except _Refused as excRefused:
                self.strProblem = str(excRefused)
                self._dblPause = time.time() + (_KEY_PAUSE if self.strProblem else _PAUSE)
            except Exception:
                # Whatever it was, the next one must be asked about again one day.
                logApp.exception("A profile could not be read")
                self._dblPause = time.time() + _PAUSE
            with self._lckAll:
                self._lstWaiting = [tupOne for tupOne in self._lstWaiting if tupOne != (intGame, strSteam)]
            time.sleep(_BETWEEN)

    def _keep(self, strKey: str, objNew: Profile) -> None:
        """Remembers it, and lets the oldest go when there are too many."""
        with self._lckAll:
            self._dicAll[strKey] = objNew
            if len(self._dicAll) > _MOST:
                self._dicAll = dict(sorted(self._dicAll.items(), key=lambda tupOne: -tupOne[1].dblAt)[:_MOST])
            write_json(self._pthFile, {strOne: to_row(objOne) for strOne, objOne in self._dicAll.items()})

    def _ask(self, intGame: int, strSteam: str) -> Profile:
        """Everybody who may know something."""
        objNew = Profile()
        if strKey := self._fncKey(STEAM_KEY):
            self._steam(objNew, strKey, intGame, strSteam)
        if (strGame := _ON_FACEIT.get(intGame)) and (strKey := self._fncKey(FACEIT_KEY)):
            dicAsk = {"game": strGame, "game_player_id": strSteam}
            dicHeaders = {"Authorization": f"Bearer {strKey}"}
            varSaid = _fetch(f"{_FACEIT}?{urlencode(dicAsk)}", "FACEIT", (401, 403), dicHeaders)
            intLevel = _whole(_in(varSaid, "games", strGame, "skill_level"))
            if 1 <= intLevel <= 10:
                objNew.strShown, objNew.intRank = f"FACEIT {intLevel}", intLevel * 3
        return objNew

    @staticmethod
    def _steam(objNew: Profile, strKey: str, intGame: int, strSteam: str) -> None:
        """The hours, and the kills where the game keeps them. Both only when the profile is public.

        The answer has all games of somebody, so what they play besides this one costs no question.
        """
        dicAsk = {"key": strKey, "steamid": strSteam}
        dicHours = {"include_appinfo": 1, "include_played_free_games": 1}
        strUrl = f"{_STEAM}/IPlayerService/GetOwnedGames/v1/?{urlencode(dicAsk | dicHours)}"
        varGames = _in(_fetch(strUrl, "Steam", (401, 403)), "response", "games")
        lstOther: list[tuple[int, str]] = []
        for varOne in varGames if isinstance(varGames, list) else ():
            intHours = _whole(_in(varOne, "playtime_forever")) // 60
            if _in(varOne, "appid") == intGame:
                objNew.intHours = intHours
            elif intHours and (strName := " ".join(str(_in(varOne, "name") or "").split())[:60]):
                lstOther.append((intHours, strName))
        objNew.strOther = ", ".join(
            f"{strName} ({intHours:,}\u00a0h)" for intHours, strName in sorted(lstOther, reverse=True)[:3]
        )
        if not objNew.intHours:
            return
        # Here the same refusal only means that this game has no statistics, or that they are private.
        strUrl = f"{_STEAM}/ISteamUserStats/GetUserStatsForGame/v2/?{urlencode(dicAsk | {'appid': intGame})}"
        varStats = _in(_fetch(strUrl, "Steam", ()), "playerstats", "stats")
        dicStats = {
            str(_in(varOne, "name")).casefold(): _whole(_in(varOne, "value"))
            for varOne in (varStats if isinstance(varStats, list) else ())
        }
        intKills, intDeaths = (
            next((dicStats[strOne] for strOne in tupNames if dicStats.get(strOne, 0) > 0), 0)
            for tupNames in (_KILLS, _DEATHS)
        )
        if intKills and intDeaths:
            objNew.dblKills = round(intKills / intDeaths, 2)


class _Refused(Exception):
    """A pause is needed. The words say why, when the host can do something about it."""


def _fetch(strUrl: str, strWho: str, tupKey: tuple[int, ...], dicHeaders: dict[str, str] | None = None) -> Any:
    """Asks. ``tupKey`` are the refusals that mean a wrong key. The address holds the key, so it is never written down."""
    try:
        return fetch_json(strUrl, dicHeaders=dicHeaders, dblTimeout=10)
    except DownloadError as excError:
        excCause = excError.__cause__
        intCode = excCause.code if isinstance(excCause, urllib.error.HTTPError) else 0
    if intCode in tupKey:
        raise _Refused(f"{strWho} does not accept your key.")
    if intCode in (0, 429) or intCode >= 502:
        raise _Refused
    return None


def _in(varIs: Any, *tupWay: str) -> Any:
    """What stands there in an answer, or nothing."""
    for strOne in tupWay:
        varIs = varIs.get(strOne) if isinstance(varIs, dict) else None
    return varIs


def _whole(varIs: Any) -> int:
    """A number out of an answer."""
    blnNumber = isinstance(varIs, int | float) and not isinstance(varIs, bool) and math.isfinite(varIs)
    return min(max(int(varIs), 0), 10**9) if blnNumber else 0
