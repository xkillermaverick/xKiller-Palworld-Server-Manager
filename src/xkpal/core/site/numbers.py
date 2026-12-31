"""The server's numbers for Prometheus, and for Grafana behind it. Only a program with the key can read them.

There is no page for people here: one address, /metrics, with a line for each number. While nobody made a key, the
address does not exist.
"""

from __future__ import annotations

import hmac
import secrets
from typing import TYPE_CHECKING

from aiohttp import web

from .answering import said

if TYPE_CHECKING:
    from ..engine import Engine
    from ..engine.states import Snapshot
    from .server import Server

PLACE = "/metrics"
KEPT_AS = "numbers"  # What the key is called among the app's passwords.


def turn(objEngine: Engine, blnOn: bool) -> None:
    """Makes a key, or throws it away. Turning it on again makes a new one, so an old copy is worth nothing."""
    objEngine.objSecrets.set(KEPT_AS, secrets.token_urlsafe(32) if blnOn else "")


def setup(strAddress: str, strKey: str) -> str:
    """What belongs into prometheus.yml. The certificate of the app is its own, so nobody has signed it."""
    strWay, _, strHost = strAddress.partition("://")
    lstLines = [
        "  - job_name: palworld",
        f"    scheme: {strWay}",
        "    authorization:",
        f"      credentials: {strKey}",
        "    static_configs:",
        f"      - targets: ['{strHost}']",
    ]
    if strWay == "https":
        lstLines[2:2] = ["    tls_config:", "      insecure_skip_verify: true"]
    return "\n".join(lstLines) + "\n"


def lines(objNow: Snapshot, strName: str) -> str:
    """Every number in Prometheus' own format. What the server does not say now is left out, and is not a zero."""
    objMetrics = objNow.objMetrics
    lstAll: list[tuple[str, str, float | None]] = [
        ("up", "1 while the server answers", int(objNow.running and objMetrics is not None)),
        ("cpu_percent", "Processor used by the server, 100 for one core", objNow.dblCpu if objNow.running else None),
        ("memory_bytes", "Memory used by the server", objNow.intMemory if objNow.running else None),
        ("start_time_seconds", "When the server was started", objNow.dblStartedAt),
        ("settings_waiting", "World settings that wait for a restart", objNow.intSettingsWaiting),
    ]
    if objMetrics:
        lstAll += [
            ("players", "Players online", objMetrics.intPlayers),
            ("players_max", "Room for players", objMetrics.intMaxPlayers),
            ("fps", "Frames per second of the server", objMetrics.intFps),
            ("frame_time_ms", "Milliseconds for one frame", objMetrics.dblFrameTime),
            ("bases", "Bases in the world", objMetrics.intBases),
            ("world_days", "Days in the world", objMetrics.intDays),
        ]
    # These three signs would end the name early.
    strLabel = strName.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return "".join(
        f'# HELP palworld_{strWhat} {strHelp}\n# TYPE palworld_{strWhat} gauge\npalworld_{strWhat}{{server="{strLabel}"}} {dblIs}\n'
        for strWhat, strHelp, dblIs in lstAll
        if dblIs is not None
    )


class Numbers:
    """The address that a program asks every few seconds."""

    def __init__(self, objServer: Server) -> None:
        """Reads nothing before somebody asks."""
        self._objHost = objServer.objHost

    def add_routes(self, objRouter: web.UrlDispatcher) -> None:
        """What can be asked for here."""
        objRouter.add_get(PLACE, self._tell)

    async def _tell(self, objRequest: web.Request) -> web.Response:
        """All numbers, for whoever has the key."""
        strKey = self._objHost.objEngine.objSecrets.get(KEPT_AS)
        if not strKey:
            raise web.HTTPNotFound
        strGiven = objRequest.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(strGiven.encode(), strKey.encode()):
            return said(401, "The key is not right.")
        return web.Response(
            text=lines(self._objHost.objEngine.objSnapshot, self._objHost.title),
            headers={"Content-Type": "text/plain; version=0.0.4; charset=utf-8"},
        )
