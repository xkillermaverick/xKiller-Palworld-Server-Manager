"""Talks to the server's official REST API ."""

from __future__ import annotations

import base64
import http.client
import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote


class RestError(RuntimeError):
    """The server could not be reached or refused the request."""


class WrongPassword(RestError):
    pass


@dataclass(frozen=True, slots=True)
class ServerInfo:
    version: str = ""
    name: str = ""
    description: str = ""
    world: str = ""


@dataclass(frozen=True, slots=True)
class Metrics:
    fps: int = 0
    frame_time: float = 0.0
    players: int = 0
    max_players: int = 0
    uptime: int = 0
    bases: int = 0
    days: int = 0


@dataclass(frozen=True, slots=True)
class Player:
    name: str
    user_id: str
    player_id: str = ""
    account: str = ""
    ip: str = ""
    ping: float = 0.0
    level: int = 0
    buildings: int = 0
    x: float = 0.0
    y: float = 0.0


@dataclass(frozen=True, slots=True)
class Actor:
    kind: str
    name: str
    guild: str
    guild_id: str
    level: int
    x: float
    y: float


def map_position(x: float, y: float) -> tuple[int, int]:
    """World position to the numbers shown on the in-game map. The axes really do swap."""
    return round((y - 158000) / 459), round((x + 123888) / 459)


def _number(value: Any, kind: type = int) -> Any:
    try:
        return kind(value)
    except (TypeError, ValueError, OverflowError):
        return kind(0)


class RestClient:
    """One short connection per request, so nothing stays open between checks."""

    def __init__(self, port: int, password: str, *, host: str = "127.0.0.1", timeout: float = 5.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        token = base64.b64encode(f"admin:{password}".encode()).decode("ascii")
        self._headers = {"Authorization": f"Basic {token}", "Accept": "application/json"}

    def _request(self, method: str, name: str, body: dict[str, Any] | None = None, timeout: float | None = None) -> bytes:
        connection = http.client.HTTPConnection(self.host, self.port, timeout=timeout or self.timeout)
        headers = dict(self._headers)
        payload = b""
        if method == "POST":
            # The server expects a length even when there is nothing to send.
            if body is not None:
                payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
                headers["Content-Type"] = "application/json"
            headers["Content-Length"] = str(len(payload))
        try:
            connection.request(method, f"/v1/api/{quote(name)}", body=payload or None, headers=headers)
            response = connection.getresponse()
            data = response.read()
            status = response.status
        except (OSError, http.client.HTTPException) as error:
            place = f"port {self.port}" if self.host == "127.0.0.1" else f"{self.host}, port {self.port}"
            raise RestError(f"The server is not answering on {place}.") from error
        finally:
            connection.close()
        if status == 401:
            raise WrongPassword("The server did not accept the admin password.")
        if status != 200:
            detail = data.decode("utf-8", errors="replace").strip()[:200]
            raise RestError(f"The server refused the request ({status}). {detail}".strip())
        return data

    def _json(self, name: str) -> dict[str, Any]:
        data = self._request("GET", name)
        try:
            value = json.loads(data.decode("utf-8", errors="replace"))
        except ValueError as error:
            raise RestError("The server sent an answer that could not be read.") from error
        if not isinstance(value, dict):
            raise RestError("The server sent an unexpected answer.")
        return value

    def info(self) -> ServerInfo:
        raw = self._json("info")
        return ServerInfo(
            version=str(raw.get("version", "")),
            name=str(raw.get("servername", "")),
            description=str(raw.get("description", "")),
            world=str(raw.get("worldguid", "")),
        )

    def metrics(self) -> Metrics:
        raw = self._json("metrics")
        return Metrics(
            fps=_number(raw.get("serverfps")),
            frame_time=_number(raw.get("serverframetime"), float),
            players=_number(raw.get("currentplayernum")),
            max_players=_number(raw.get("maxplayernum")),
            uptime=_number(raw.get("uptime")),
            bases=_number(raw.get("basecampnum")),
            days=_number(raw.get("days")),
        )

    def players(self) -> list[Player]:
        rows = self._json("players").get("players", [])
        found = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            found.append(
                Player(
                    name=str(row.get("name") or "Joining"),
                    user_id=str(row.get("userId") or ""),
                    player_id=str(row.get("playerId") or ""),
                    account=str(row.get("accountName") or ""),
                    ip=str(row.get("ip") or ""),
                    ping=_number(row.get("ping"), float),
                    level=_number(row.get("level")),
                    buildings=_number(row.get("building_count")),
                    x=_number(row.get("location_x"), float),
                    y=_number(row.get("location_y"), float),
                )
            )
        return found

    def world_actors(self) -> list[Actor]:
        """Players, bases and Pals. The server must be started with its live map data on."""
        found = []
        for row in self._json("game-data").get("ActorData") or []:
            if not isinstance(row, dict):
                continue
            kind = str(row.get("UnitType") or row.get("Type") or "")
            found.append(
                Actor(
                    kind=kind,
                    name=str(row.get("NickName") or ""),
                    guild=str(row.get("GuildName") or ""),
                    guild_id=str(row.get("GuildID") or ""),
                    level=_number(row.get("level")),
                    x=_number(row.get("LocationX"), float),
                    y=_number(row.get("LocationY"), float),
                )
            )
        return found

    def settings(self) -> dict[str, Any]:
        return self._json("settings")

    def announce(self, message: str) -> None:
        self._request("POST", "announce", {"message": message})

    def kick(self, user_id: str, message: str = "") -> None:
        self._request("POST", "kick", {"userid": user_id, "message": message})

    def ban(self, user_id: str, message: str = "") -> None:
        self._request("POST", "ban", {"userid": user_id, "message": message})

    def unban(self, user_id: str) -> None:
        self._request("POST", "unban", {"userid": user_id})

    def save(self) -> None:
        self._request("POST", "save", timeout=60)

    def shutdown(self, seconds: int = 1, message: str = "") -> None:
        self._request("POST", "shutdown", {"waittime": max(1, seconds), "message": message or "Server closing"})

    def stop(self) -> None:
        self._request("POST", "stop")
