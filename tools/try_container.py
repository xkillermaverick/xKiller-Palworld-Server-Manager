"""Tries the image of packaging/container for real: the first account, a server from Steam, and the end of it all.

Needs Docker and about 10 GB. Used by .github/workflows/container.yml, and by hand: python tools/try_container.py
"""

from __future__ import annotations

import http.cookiejar
import json
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

IMAGE, NAME, PORT = "xkiller-palworld", "xkiller-palworld-try", 18480
HERE = f"https://localhost:{PORT}"
OPENER = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=ssl._create_unverified_context()),
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
)


def docker(*tupWords: str) -> str:
    """Runs Docker and gives back what it says."""
    objSaid = subprocess.run(["docker", *tupWords], capture_output=True, text=True, check=False)
    if objSaid.returncode:
        raise SystemExit(f"docker {' '.join(tupWords)}: {objSaid.stdout}{objSaid.stderr}")
    return objSaid.stdout + objSaid.stderr


def ask(strPath: str, dicWhat: dict[str, Any] | None = None) -> Any:
    """Asks the control panel like a browser does."""
    from xkpal.core.site.server import MARK

    dicHeaders = {"Origin": HERE, MARK: "1", "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json"}
    bytBody = json.dumps(dicWhat).encode() if dicWhat is not None else None
    with OPENER.open(urllib.request.Request(f"{HERE}{strPath}", bytBody, dicHeaders), timeout=30) as objAnswer:
        return json.loads(objAnswer.read())


def wait(strWhat: str, fncReady: Callable[[], Any], intSeconds: int) -> Any:
    """Waits until something is there, or gives up with the log."""
    print(strWhat, flush=True)
    dblEnd = time.monotonic() + intSeconds
    while time.monotonic() < dblEnd:
        if "did not finish" in (strSaid := docker("logs", NAME)):
            raise SystemExit(f"This went wrong: {strWhat}\n{strSaid}")
        try:
            if varFound := fncReady():
                return varFound
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(2)
    raise SystemExit(f"This took too long: {strWhat}\n{docker('logs', NAME)}")


def main() -> int:
    """The whole way of somebody who rents a computer without a screen."""
    lstRun = ["run", "-d", "--name", NAME, "--stop-timeout", "120", "-p", f"{PORT}:{PORT}"]
    lstRun += [
        "-e",
        "XKPAL_ACCEPT_AGREEMENT=yes",
        "-e",
        f"XKPAL_PANEL_PORT={PORT}",
        "-e",
        "XKPAL_PANEL_NAME=localhost",
        IMAGE,
    ]
    docker(*lstRun)
    try:
        objLink = wait("The link for the first account", lambda: re.search(r"#invite=([\w-]+)", docker("logs", NAME)), 90)
        ask("/api/accept", {"invite": objLink[1], "password": "seven quiet lamps"})
        assert ask("/api/me")["role"] == "Founder"
        assert ask("/api/state")["state"] == "no_server"
        ask("/api/act", {"action": "update"})
        wait("The server from Steam", lambda: ask("/api/state")["state"] == "stopped", 1500)
        ask("/api/act", {"action": "start"})
        wait("The server runs", lambda: ask("/api/state")["link"] == "ready", 300)
        docker("stop", NAME)
        assert docker("inspect", "-f", "{{.State.ExitCode}}", NAME).strip() == "0", docker("logs", NAME)
        strSaid = docker("logs", NAME)
        assert "Server stopped" in strSaid, strSaid
        docker("start", NAME)
        wait("It comes back with the server", lambda: ask("/api/state")["link"] == "ready", 300)
        assert docker("logs", NAME).count("#invite=") == 1, "The link of the founder was given out a second time."
    finally:
        print(docker("logs", NAME)[-6000:])
        docker("rm", "-f", "-v", NAME)
    print("Everything worked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
