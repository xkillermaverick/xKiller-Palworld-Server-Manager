"""Control panels that run the server: AMP, Pelican and Pterodactyl. They can be on this computer or on another one.

AMP signs in with a name and a password, the other two with a key. Those are kept with the app's other secrets and are
only sent over HTTPS, or inside the home network.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote, urlsplit

import psutil

from ..process import Usage
from .base import WayError
from .keeper import Found, Keeper, Phase

_LIMIT = 4 * 1024**2
# What AMP's numbers for the state of a server mean. The ones in between are steps of starting or stopping.
_AMP_PHASES = {0: Phase.STOPPED, 20: Phase.RUNNING, 30: Phase.STARTING, 40: Phase.STOPPING, 75: Phase.WORKING}
_AMP_PHASES |= {5: Phase.STARTING, 7: Phase.STARTING, 10: Phase.STARTING, 60: Phase.WORKING, 70: Phase.WORKING}
_AMP_PHASES |= {50: Phase.STOPPED, 80: Phase.WORKING, 100: Phase.STOPPED}
_PANEL_PHASES = {
    "running": Phase.RUNNING,
    "starting": Phase.STARTING,
    "stopping": Phase.STOPPING,
    "offline": Phase.STOPPED,
    "stopped": Phase.STOPPED,
}


class _NoDetours(urllib.request.HTTPRedirectHandler):
    """Refuses to be sent elsewhere, because a password would go along."""

    def redirect_request(self, *_tupDetails: object, **_dicDetails: object) -> None:
        """Never follows."""
        return


_OPENER = urllib.request.build_opener(_NoDetours)


def tidy_url(strUrl: str) -> str:
    """The panel's address without anything behind it. Refuses one that would send a password in the open."""
    strUrl = strUrl.strip().rstrip("/")
    if "://" not in strUrl:
        strUrl = (
            f"http://{strUrl}" if _at_home(strUrl.partition("/")[0].rpartition(":")[0] or strUrl) else f"https://{strUrl}"
        )
    objParts = urlsplit(strUrl)
    if objParts.scheme not in ("http", "https") or not objParts.hostname or objParts.username:
        raise WayError("Type the address of the panel, for example http://192.168.1.20:8080.")
    if objParts.scheme == "http" and not _at_home(objParts.hostname):
        raise WayError("This panel is not in your own network, so its address has to start with https://.")
    return f"{objParts.scheme}://{objParts.netloc}{objParts.path}".rstrip("/")


def _at_home(strHost: str) -> bool:
    """Says if a computer is this one or in the same private network."""
    try:
        lstPlaces = {str(tupItem[4][0]) for tupItem in socket.getaddrinfo(strHost.strip("[]"), None)}
    except OSError:
        return False
    # Tailscale and similar networks use the shared range, and what is sent there is already sealed.
    objShared = ipaddress.ip_network("100.64.0.0/10")
    lstFound = [ipaddress.ip_address(strPlace.partition("%")[0]) for strPlace in lstPlaces]
    return bool(lstFound) and all(
        objPlace.is_private or objPlace.is_loopback or (objPlace.version == 4 and objPlace in objShared)
        for objPlace in lstFound
    )


def call(strUrl: str, dicBody: Mapping[str, object] | None = None, dicHeaders: Mapping[str, str] | None = None) -> Any:
    """Asks a panel something and reads the answer."""
    objRequest = urllib.request.Request(
        strUrl,
        data=None if dicBody is None else json.dumps(dicBody).encode(),
        headers={"Accept": "application/json", "Content-Type": "application/json", **(dicHeaders or {})},
    )
    try:
        with _OPENER.open(objRequest, timeout=8) as objAnswer:
            varRaw = objAnswer.read(_LIMIT + 1)
    except urllib.error.HTTPError as excError:
        excError.close()
        if excError.code in (401, 403):
            raise WayError("The panel refused. Check who signs in, and what that user may do there.") from None
        if excError.code == 404:
            raise WayError("The panel does not know this server any more.") from None
        raise WayError(f"The panel answered with error {excError.code}.") from None
    except (OSError, ValueError) as excError:
        varReason = getattr(excError, "reason", excError)
        if "CERTIFICATE" in str(varReason).upper():
            raise WayError("The panel's certificate could not be checked, so nothing was sent to it.") from None
        raise WayError("The panel does not answer. Is it running, and is its address right?") from None
    if len(varRaw) > _LIMIT:
        raise WayError("The panel's answer is far too long.")
    try:
        return json.loads(varRaw) if varRaw.strip() else {}
    except ValueError:
        raise WayError("What answers at this address is not the panel.") from None


class Amp(Keeper):
    """AMP by CubeCoders. Its main page lists all servers, and each of them has its own sign-in behind it."""

    strTitle = "AMP"
    blnDistant = True

    def __init__(self, strUrl: str, strUser: str, strPassword: str, strId: str = "") -> None:
        """Uses the server with this id, or the panel itself when it holds only one."""
        super().__init__(strId)
        self._strUrl, self._strUser, self._strPassword = strUrl, strUser.strip(), strPassword
        self._dicSessions: dict[str, str] = {}
        self._lckSession = threading.Lock()
        # Called when its part of AMP answers and before the server starts, because AMP writes the settings file then.
        self.fncBefore: Callable[[], object] = lambda: None

    def _sign_in(self, strBase: str) -> str:
        """Signs in once and remembers the session."""
        with self._lckSession:
            if strBase not in self._dicSessions:
                dicWho = {"username": self._strUser, "password": self._strPassword, "token": "", "rememberMe": False}
                varAnswer = call(f"{strBase}/API/Core/Login", dicWho)
                if not isinstance(varAnswer, dict) or not varAnswer.get("success"):
                    varReason = varAnswer.get("resultReason") if isinstance(varAnswer, dict) else ""
                    raise WayError(f"AMP did not let this user in. {str(varReason or '')[:120]}".strip())
                self._dicSessions[strBase] = str(varAnswer.get("sessionID") or "")
            return self._dicSessions[strBase]

    def _ask(self, strBase: str, strWhat: str, **dicMore: object) -> Any:
        """One call. A session that ran out is replaced once."""
        for blnAgain in (True, False):
            varAnswer = call(f"{strBase}/API/{strWhat}", {"SESSIONID": self._sign_in(strBase), **dicMore})
            strTitle = str(varAnswer.get("Title") or "") if isinstance(varAnswer, dict) else ""
            if "unauthor" in strTitle.lower() or "session" in strTitle.lower():
                with self._lckSession:
                    self._dicSessions.pop(strBase, None)
                if blnAgain:
                    continue
                raise WayError("AMP does not let this user do that. Its role needs the right to manage this server.")
            if strTitle and "StackTrace" in varAnswer:
                raise WayError(f"AMP could not do that: {str(varAnswer.get('Message') or strTitle)[:160]}")
            # Newer versions put lists inside "result".
            return varAnswer["result"] if isinstance(varAnswer, dict) and list(varAnswer) == ["result"] else varAnswer
        raise WayError("AMP did not answer.")

    @property
    def _base(self) -> str:
        """The panel's own address."""
        return tidy_url(self._strUrl)

    @property
    def _server(self) -> str:
        """The address of the chosen server, behind the panel's own."""
        return f"{self._base}/API/ADSModule/Servers/{quote(self.strId, safe='')}" if self.strId else self._base

    def find(self, _strFolder: str = "") -> list[Found]:
        """Every server the user may see there. The ones for Palworld come first."""
        lstFound: list[tuple[bool, Found]] = []
        for dicTarget in self._ask(self._base, "ADSModule/GetInstances") or []:
            for dicItem in dicTarget.get("AvailableInstances") or [] if isinstance(dicTarget, dict) else []:
                if str(dicItem.get("Module")) == "ADS":
                    continue
                strName = str(dicItem.get("FriendlyName") or dicItem.get("InstanceName") or "")[:80]
                strKind = str(dicItem.get("ModuleDisplayName") or dicItem.get("Module") or "")[:80]
                blnGame = "palworld" in f"{strName} {strKind} {dicItem.get('InstanceName')}".lower()
                lstFound.append((not blnGame, Found(str(dicItem.get("InstanceID") or ""), strName, strKind)))
        return [objFound for _, objFound in sorted(lstFound, key=lambda tupItem: (tupItem[0], tupItem[1].strTitle.lower()))]

    def _instance(self) -> dict[str, Any]:
        """What the main page knows about the chosen server."""
        for dicTarget in self._ask(self._base, "ADSModule/GetInstances") or []:
            for dicItem in dicTarget.get("AvailableInstances") or [] if isinstance(dicTarget, dict) else []:
                if str(dicItem.get("InstanceID")) == self.strId:
                    return dicItem
        raise WayError("This server is not in AMP any more, or its user may not see it.")

    def phase(self) -> Phase:
        """What the server is doing now."""
        if self.strId and not self._instance().get("Running"):
            return Phase.STOPPED
        varStatus = self._ask(self._server, "Core/GetStatus")
        self._keep_numbers(varStatus)
        varState = varStatus.get("State") if isinstance(varStatus, dict) else None
        return _AMP_PHASES.get(varState, Phase.UNKNOWN) if isinstance(varState, int) else Phase.UNKNOWN

    def _keep_numbers(self, varStatus: Any) -> None:
        """Remembers how busy the server is, which comes with the state."""
        try:
            dicNumbers = varStatus["Metrics"]
            dblCpu = float(dicNumbers["CPU Usage"]["Percent"])
            self.objUsage = Usage(dblCpu, int(float(dicNumbers["Memory Usage"]["RawValue"]) * 1024**2))
        except (KeyError, TypeError, ValueError):
            self.objUsage = None

    def start(self) -> None:
        """Starts the part of AMP that looks after this server, and then the server."""
        if self.strId:
            dicItem = self._instance()
            if not dicItem.get("Running"):
                self._ask(self._base, "ADSModule/StartInstance", InstanceName=dicItem.get("InstanceName"))
                self.wait_for(
                    lambda: bool(self._instance().get("Running")), 90, "AMP did not start this server's part in time."
                )
                self.wait_for(self._answers, 60, "This server's part of AMP does not answer yet. Try again in a minute.")
        self.fncBefore()
        self._ask(self._server, "Core/Start")

    def options(self) -> dict[str, str]:
        """Every setting AMP has for this server, by the name AMP gives it."""
        varAll = self._ask(self._server, "Core/GetSettingsSpec")
        dicAll: dict[str, str] = {}
        for varGroup in varAll.values() if isinstance(varAll, dict) else ():
            for dicOne in varGroup if isinstance(varGroup, list) else ():
                if isinstance(dicOne, dict) and dicOne.get("Node") and not dicOne.get("ReadOnly"):
                    varIs = dicOne.get("CurrentValue")
                    if isinstance(varIs, list):
                        varIs = ",".join(map(str, varIs))
                    dicAll[str(dicOne["Node"])] = "" if varIs is None else str(varIs)
        if not dicAll:
            raise WayError("AMP does not show this user the settings of the server.")
        return dicAll

    def set_options(self, dicNew: Mapping[str, str]) -> None:
        """Changes some of them. They count from the next start of the server."""
        if self._ask(self._server, "Core/SetConfigs", data=dict(dicNew)) is False:
            raise WayError("AMP did not take the settings. Its user needs the right to change them.")

    def _answers(self) -> bool:
        """Says if the server's part of AMP lets this app in."""
        try:
            self._sign_in(self._server)
        except WayError:
            return False
        return True

    def stop(self) -> None:
        """Asks AMP to stop the server. AMP itself saves first."""
        self._ask(self._server, "Core/Stop")

    def kill(self) -> None:
        """Lets AMP end the server at once."""
        self._ask(self._server, "Core/Kill")

    def update(self) -> bool:
        """Lets AMP update the server."""
        self._ask(self._server, "Core/UpdateApplication")
        return True

    def log(self) -> str:
        """The newest lines of AMP's console, since the last time."""
        varNews = self._ask(self._server, "Core/GetUpdates")
        lstLines = varNews.get("ConsoleEntries") if isinstance(varNews, dict) else None
        return "\n".join(str(dicLine.get("Contents") or "") for dicLine in lstLines or [] if isinstance(dicLine, dict))


class Panel(Keeper):
    """Pelican and Pterodactyl, which understand the same calls."""

    strTitle = "Pelican or Pterodactyl"
    blnDistant = True

    def __init__(self, strUrl: str, strKey: str, strId: str = "") -> None:
        """Uses the key of one user of the panel."""
        super().__init__(strId)
        self._strUrl, self._strKey = strUrl, strKey.strip()

    def _ask(self, strWhat: str, dicBody: Mapping[str, object] | None = None) -> Any:
        """One call with the key."""
        return call(f"{tidy_url(self._strUrl)}/api/client{strWhat}", dicBody, {"Authorization": f"Bearer {self._strKey}"})

    @property
    def _server(self) -> str:
        """Where the chosen server is."""
        if not self.strId:
            raise WayError("Choose which server on the panel this is.")
        return f"/servers/{quote(self.strId, safe='')}"

    def find(self, _strFolder: str = "") -> list[Found]:
        """Every server the user may see there. The ones for Palworld come first."""
        lstFound: list[tuple[bool, Found]] = []
        for dicItem in self._ask("").get("data") or []:
            dicServer = dicItem.get("attributes") or {}
            strName, strMore = str(dicServer.get("name") or "")[:80], str(dicServer.get("description") or "")[:80]
            blnGame = "palworld" in f"{strName} {strMore} {dicServer.get('docker_image')}".lower()
            lstFound.append((not blnGame, Found(str(dicServer.get("identifier") or ""), strName, strMore)))
        return [objFound for _, objFound in sorted(lstFound, key=lambda tupItem: (tupItem[0], tupItem[1].strTitle.lower()))]

    def phase(self) -> Phase:
        """What the server is doing now."""
        dicNow = self._ask(f"{self._server}/resources").get("attributes") or {}
        dicNumbers = dicNow.get("resources") or {}
        # The panel counts one full core as 100, and this app the whole processor.
        dblCpu = float(dicNumbers.get("cpu_absolute") or 0) / (psutil.cpu_count() or 1)
        self.objUsage = Usage(round(min(dblCpu, 100.0), 1), int(dicNumbers.get("memory_bytes") or 0))
        return _PANEL_PHASES.get(str(dicNow.get("current_state")), Phase.UNKNOWN)

    def _signal(self, strSignal: str) -> None:
        """Sends one of the panel's four orders."""
        self._ask(f"{self._server}/power", {"signal": strSignal})

    def start(self) -> None:
        """Starts the server."""
        self._signal("start")

    def stop(self) -> None:
        """Asks the server to stop."""
        self._signal("stop")

    def kill(self) -> None:
        """Ends the server at once."""
        self._signal("kill")
