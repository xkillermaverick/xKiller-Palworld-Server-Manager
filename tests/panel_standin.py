"""Stand-ins for AMP and for Pelican or Pterodactyl, which start and stop the stand-in server when they are asked."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

USER, PASSWORD, KEY = "manager", "only for the tests", "ptlc_only_for_the_tests"
PALWORLD, OTHER = "11111111-2222-3333-4444-555555555555", "99999999-2222-3333-4444-555555555555"


class PanelStandin:
    """One web server that answers like both kinds of panel."""

    def __init__(self) -> None:
        """Starts on a free port with a server that is off."""
        self.lstOrders: list[str] = []
        self.blnUp, self.blnInstanceUp = False, False
        self.intLogins = 0
        self.setSessions: set[str] = set()
        # What AMP keeps of the world settings, by its own names.
        self.dicOptions = {
            "Meta.GenericModule.ExpRate": "1",
            "Meta.GenericModule.bIsPvP": "False",
            "Meta.GenericModule.ServerDescription": "From AMP",
            "Meta.GenericModule.CrossplayPlatforms": "Steam,Xbox",
            "Meta.GenericModule.PublicPort": "{{$ServerPort}}",
            "GenericModule.App.MaxUsers": "20",
            "GenericModule.App.RemoteAdminPassword": "",
        }
        self.fncOrder: Callable[[str], None] = lambda _strOrder: None
        objPanel = self

        class Handler(BaseHTTPRequestHandler):
            """Passes each question on."""

            def _answer(self) -> None:
                """Reads the question and writes the answer."""
                intLength = int(self.headers.get("Content-Length") or 0)
                dicBody = json.loads(self.rfile.read(intLength) or b"{}")
                if self.path.startswith("/api/client"):
                    intCode, varAnswer = objPanel.pelican(self.path, dicBody, self.headers.get("Authorization") or "")
                else:
                    intCode, varAnswer = 200, objPanel.amp(self.path, dicBody)
                varRaw = b"" if varAnswer is None else json.dumps(varAnswer).encode()
                self.send_response(intCode)
                self.send_header("Content-Length", str(len(varRaw)))
                self.end_headers()
                self.wfile.write(varRaw)

            def do_GET(self) -> None:
                """A question without a body."""
                self._answer()

            def do_POST(self) -> None:
                """A question with a body."""
                self._answer()

            def log_message(self, *_tupWords: object) -> None:
                """Stays quiet."""

        self._objWeb = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.strUrl = f"http://127.0.0.1:{self._objWeb.server_address[1]}"
        threading.Thread(target=self._objWeb.serve_forever, daemon=True).start()

    def close(self) -> None:
        """Ends the web server."""
        self._objWeb.shutdown()
        self._objWeb.server_close()

    def _order(self, strOrder: str) -> None:
        """Writes an order down and carries it out."""
        self.lstOrders.append(strOrder)
        self.blnUp = strOrder.lower() in ("start", "restart")
        self.fncOrder(strOrder.lower())

    def amp(self, strPath: str, dicBody: dict[str, Any]) -> Any:
        """AMP's answers. Errors come with code 200, as AMP does it."""
        strBase, _, strWhat = strPath.rpartition("/API/")
        if strWhat == "Core/Login":
            self.intLogins += 1
            if (dicBody["username"], dicBody["password"]) != (USER, PASSWORD):
                return {"success": False, "resultReason": "Invalid username or password."}
            strSession = f"session-{self.intLogins}{strBase}"
            self.setSessions.add(strSession)
            return {"success": True, "sessionID": strSession}
        # Each part of AMP has its own sign-ins, and the panel's own ones end without a path.
        strSession = str(dicBody.get("SESSIONID"))
        if strSession not in self.setSessions or (strBase and not strSession.endswith(strBase)):
            return {"Title": "Unauthorized Access", "Message": "Session.Exists", "StackTrace": ""}
        dicGame = {"InstanceID": PALWORLD, "InstanceName": "Palworld01", "FriendlyName": "Clan server"}
        dicGame |= {"Module": "GenericModule", "ModuleDisplayName": "Palworld", "Running": self.blnInstanceUp}
        match strWhat:
            case "ADSModule/GetInstances":
                dicPanel = {"InstanceID": "0", "InstanceName": "ADS01", "Module": "ADS", "Running": True}
                dicOther = {"InstanceID": OTHER, "InstanceName": "Mine01", "FriendlyName": "A mine", "Module": "Minecraft"}
                return [{"AvailableInstances": [dicPanel, dicOther, dicGame]}]
            case "ADSModule/StartInstance":
                self.blnInstanceUp = dicBody["InstanceName"] == "Palworld01"
                return {"Status": self.blnInstanceUp}
            case "Core/GetStatus":
                dicNumbers = {"CPU Usage": {"Percent": 12}, "Memory Usage": {"RawValue": 5000}}
                return {"State": 20 if self.blnUp else 0, "Metrics": dicNumbers}
            case "Core/GetSettingsSpec":
                lstAll = [{"Node": strNode, "CurrentValue": strIs} for strNode, strIs in self.dicOptions.items()]
                return {"Palworld": lstAll[:4], "Limits": [*lstAll[4:], {"Node": "Core.Version", "ReadOnly": True}]}
            case "Core/SetConfigs":
                self.dicOptions |= dicBody["data"]
                return True
            case "Core/GetUpdates":
                return {"ConsoleEntries": [{"Contents": "The server says hello"}]}
        self._order(strWhat.removeprefix("Core/"))
        return {"Status": True}

    def pelican(self, strPath: str, dicBody: dict[str, Any], strKey: str) -> tuple[int, Any]:
        """The answers of Pelican and Pterodactyl."""
        if strKey != f"Bearer {KEY}":
            return 403, {"errors": []}
        match strPath.removeprefix("/api/client"):
            case "":
                dicGame = {"identifier": "d3aac109", "name": "Clan server", "description": "Palworld"}
                return 200, {"data": [{"attributes": {"identifier": "aaa", "name": "A mine"}}, {"attributes": dicGame}]}
            case "/servers/d3aac109/resources":
                dicNumbers = {"memory_bytes": 5 * 1024**3, "cpu_absolute": 50.0}
                return 200, {
                    "attributes": {"current_state": "running" if self.blnUp else "offline", "resources": dicNumbers}
                }
            case "/servers/d3aac109/power":
                self._order(dicBody["signal"])
                return 204, None
        return 404, {"errors": []}
