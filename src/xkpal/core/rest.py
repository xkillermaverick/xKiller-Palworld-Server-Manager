"""Talks to the server's official REST API."""

from __future__ import annotations

import base64
import errno
import http.client
import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from .layout import MAC

# The longest message the game shows in one piece.
MESSAGE_LIMIT = 200


class RestError(RuntimeError):
    """The server could not be reached or refused the request."""


class WrongPassword(RestError):
    """The admin password does not match the server's."""

    pass


@dataclass(frozen=True, slots=True)
class ServerInfo:
    """The server's name and version."""

    strVersion: str = ""
    strName: str = ""
    strDescription: str = ""
    strWorld: str = ""


@dataclass(frozen=True, slots=True)
class Metrics:
    """The server's numbers."""

    intFps: int = 0
    dblFrameTime: float = 0.0
    intPlayers: int = 0
    intMaxPlayers: int = 0
    intUptime: int = 0
    intBases: int = 0
    intDays: int = 0


@dataclass(frozen=True, slots=True)
class Player:
    """One player who is on the server."""

    strName: str
    strUserId: str
    strPlayerId: str = ""
    strAccount: str = ""
    strIp: str = ""
    dblPing: float = 0.0
    intLevel: int = 0
    intBuildings: int = 0
    dblX: float = 0.0
    dblY: float = 0.0


@dataclass(frozen=True, slots=True)
class Actor:
    """One thing on the map: a player, a Pal or a base."""

    strKind: str
    strName: str
    strGuild: str
    strGuildId: str
    intLevel: int
    dblX: float
    dblY: float


def map_position(dblX: float, dblY: float) -> tuple[int, int]:
    """World position to the numbers shown on the in-game map. The axes really do swap."""
    return round((dblY - 158000) / 459), round((dblX + 123888) / 459)


def _number(varValue: Any, typKind: type = int) -> Any:
    """Reads a number and takes 0 for anything else."""
    try:
        return typKind(varValue)
    except (TypeError, ValueError, OverflowError):
        return typKind(0)


class RestClient:
    """One short connection per request, so nothing stays open between checks."""

    def __init__(self, intPort: int, strPassword: str, *, strHost: str = "127.0.0.1", dblTimeout: float = 5.0) -> None:
        """Gets ready to talk to one server. Nothing is sent yet."""
        self.strHost = strHost
        self.intPort = intPort
        self.dblTimeout = dblTimeout
        strToken = base64.b64encode(f"admin:{strPassword}".encode()).decode("ascii")
        self._dicHeaders = {"Authorization": f"Basic {strToken}", "Accept": "application/json"}

    def _request(
        self, strMethod: str, strName: str, dicBody: dict[str, Any] | None = None, dblTimeout: float | None = None
    ) -> bytes:
        """Sends one request and turns every failure into plain words."""
        objConnection = http.client.HTTPConnection(self.strHost, self.intPort, timeout=dblTimeout or self.dblTimeout)
        dicHeaders = dict(self._dicHeaders)
        bytPayload = b""
        if strMethod == "POST":
            # The server expects a length even when there is nothing to send.
            if dicBody is not None:
                bytPayload = json.dumps(dicBody, ensure_ascii=False).encode("utf-8")
                dicHeaders["Content-Type"] = "application/json"
            dicHeaders["Content-Length"] = str(len(bytPayload))
        try:
            objConnection.request(strMethod, f"/v1/api/{quote(strName)}", body=bytPayload or None, headers=dicHeaders)
            objResponse = objConnection.getresponse()
            bytData = objResponse.read()
            intStatus = objResponse.status
        except (OSError, http.client.HTTPException) as excError:
            strPlace = f"port {self.intPort}" if self.strHost == "127.0.0.1" else f"{self.strHost}, port {self.intPort}"
            strHint = ""
            if MAC and getattr(excError, "errno", 0) in (errno.EHOSTUNREACH, errno.ENETUNREACH):
                # Since macOS 15 an app needs permission to reach other computers at home, and gets this error without it.
                strHint = (
                    " macOS may be holding this app back. Look in System Settings, Privacy & Security, Local Network, "
                    "and allow Python or Terminal."
                )
            raise RestError(f"The server is not answering on {strPlace}.{strHint}") from excError
        finally:
            objConnection.close()
        if intStatus == 401:
            raise WrongPassword("The server did not accept the admin password.")
        if intStatus != 200:
            strDetail = bytData.decode("utf-8", errors="replace").strip()[:200]
            raise RestError(f"The server refused the request ({intStatus}). {strDetail}".strip())
        return bytData

    def _json(self, strName: str) -> dict[str, Any]:
        """Asks for something and reads the JSON answer."""
        bytData = self._request("GET", strName)
        try:
            varValue = json.loads(bytData.decode("utf-8", errors="replace"))
        except ValueError as excError:
            raise RestError("The server sent an answer that could not be read.") from excError
        if not isinstance(varValue, dict):
            raise RestError("The server sent an unexpected answer.")
        return varValue

    def info(self) -> ServerInfo:
        """The server's name and version."""
        dicRaw = self._json("info")
        return ServerInfo(
            strVersion=str(dicRaw.get("version", "")),
            strName=str(dicRaw.get("servername", "")),
            strDescription=str(dicRaw.get("description", "")),
            strWorld=str(dicRaw.get("worldguid", "")),
        )

    def metrics(self) -> Metrics:
        """The server's numbers."""
        dicRaw = self._json("metrics")
        return Metrics(
            # In its first seconds the server says -1000 and -1.
            intFps=max(0, _number(dicRaw.get("serverfps"))),
            dblFrameTime=max(0.0, _number(dicRaw.get("serverframetime"), float)),
            intPlayers=_number(dicRaw.get("currentplayernum")),
            intMaxPlayers=_number(dicRaw.get("maxplayernum")),
            intUptime=_number(dicRaw.get("uptime")),
            intBases=_number(dicRaw.get("basecampnum")),
            intDays=_number(dicRaw.get("days")),
        )

    def players(self) -> list[Player]:
        """The players who are on the server."""
        lstRows = self._json("players").get("players", [])
        lstFound = []
        for dicRow in lstRows if isinstance(lstRows, list) else []:
            if not isinstance(dicRow, dict):
                continue
            lstFound.append(
                Player(
                    strName=str(dicRow.get("name") or "Joining"),
                    strUserId=str(dicRow.get("userId") or ""),
                    strPlayerId=str(dicRow.get("playerId") or ""),
                    strAccount=str(dicRow.get("accountName") or ""),
                    strIp=str(dicRow.get("ip") or ""),
                    dblPing=_number(dicRow.get("ping"), float),
                    intLevel=_number(dicRow.get("level")),
                    intBuildings=_number(dicRow.get("building_count")),
                    dblX=_number(dicRow.get("location_x"), float),
                    dblY=_number(dicRow.get("location_y"), float),
                )
            )
        return lstFound

    def world_actors(self) -> list[Actor]:
        """Players, bases and Pals. The server must be started with its live map data on."""
        lstFound = []
        for dicRow in self._json("game-data").get("ActorData") or []:
            if not isinstance(dicRow, dict):
                continue
            strKind = str(dicRow.get("UnitType") or dicRow.get("Type") or "")
            lstFound.append(
                Actor(
                    strKind=strKind,
                    strName=str(dicRow.get("NickName") or ""),
                    strGuild=str(dicRow.get("GuildName") or ""),
                    strGuildId=str(dicRow.get("GuildID") or ""),
                    intLevel=_number(dicRow.get("level")),
                    dblX=_number(dicRow.get("LocationX"), float),
                    dblY=_number(dicRow.get("LocationY"), float),
                )
            )
        return lstFound

    def settings(self) -> dict[str, Any]:
        """The settings the running server uses."""
        return self._json("settings")

    def announce(self, strMessage: str) -> None:
        """Sends a message to everyone in the game."""
        self._request("POST", "announce", {"message": strMessage})

    def kick(self, strUserId: str, strMessage: str = "") -> None:
        """Removes a player, who may come back."""
        self._request("POST", "kick", {"userid": strUserId, "message": strMessage})

    def ban(self, strUserId: str, strMessage: str = "") -> None:
        """Bans a player."""
        self._request("POST", "ban", {"userid": strUserId, "message": strMessage})

    def unban(self, strUserId: str) -> None:
        """Removes a ban."""
        self._request("POST", "unban", {"userid": strUserId})

    def save(self) -> None:
        """Saves the world, which can take a while for a large one."""
        self._request("POST", "save", dblTimeout=60)

    def shutdown(self, intSeconds: int = 1, strMessage: str = "") -> None:
        """Closes the server after a number of seconds."""
        self._request("POST", "shutdown", {"waittime": max(1, intSeconds), "message": strMessage or "Server closing"})

    def stop(self) -> None:
        """Ends the server at once, without saving."""
        self._request("POST", "stop")
