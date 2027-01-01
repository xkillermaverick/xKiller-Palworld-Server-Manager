"""Tries the app in a container for real: the first account, a server from Steam, and the end of it all.

    python tools/try_container.py                       the image of packaging/container
    python tools/try_container.py egg portable.tar.gz   the egg for Pelican and Pterodactyl, the way their Wings runs it

Needs Docker and about 10 GB. Used by .github/workflows/container.yml.
"""

from __future__ import annotations

import http.cookiejar
import json
import re
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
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


def egg(pthPortable: Path) -> list[str]:
    """Installs what the egg says. Returns how Wings would start it: another user, and nothing to write but one folder."""
    dicEgg = json.loads((Path(__file__).parent.parent / "packaging/panels/pterodactyl.json").read_text("utf-8"))
    dicInstall, pthHome = dicEgg["scripts"]["installation"], Path(tempfile.mkdtemp())
    (pthHome / "install.sh").write_text(dicInstall["script"], "utf-8")
    lstInstall = ["run", "--rm", "-v", f"{pthHome}:/mnt/server", "-v", f"{pthPortable.resolve()}:/portable.tar.gz:ro"]
    lstInstall += ["-e", "OUTPOST_FILE=file:///portable.tar.gz", "--entrypoint", dicInstall["entrypoint"]]
    print(docker(*lstInstall, dicInstall["container"], "/mnt/server/install.sh"))
    docker("run", "--rm", "-v", f"{pthHome}:/home", "debian:stable-slim", "chown", "-R", "988:988", "/home")
    strStop = {"^C": "SIGINT"}[dicEgg["config"]["stop"]]
    lstRun = ["--read-only", "--tmpfs", "/tmp:rw,exec,nosuid,size=100M", "--user", "988:988", "--stop-signal", strStop]
    lstRun += ["-v", f"{pthHome}:/home/container", "-e", f"STARTUP={dicEgg['startup']}", "-e", "SERVER_PORT=8211"]
    return [*lstRun, next(iter(dicEgg["docker_images"].values()))]


def main() -> int:
    """The whole way of somebody who rents a computer without a screen."""
    lstRun = ["run", "-d", "--name", NAME, "--stop-timeout", "120", "-p", f"{PORT}:{PORT}"]
    for strWord in ("XKPAL_ACCEPT_AGREEMENT=yes", f"XKPAL_PANEL_PORT={PORT}", "XKPAL_PANEL_NAME=localhost"):
        lstRun += ["-e", strWord]
    docker(*lstRun, *(egg(Path(sys.argv[2])) if sys.argv[1:2] == ["egg"] else [IMAGE]))
    try:
        objLink = wait("The link for the first account", lambda: re.search(r"#invite=([\w-]+)", docker("logs", NAME)), 90)
        ask("/api/accept", {"invite": objLink[1], "password": "seven quiet lamps"})
        assert ask("/api/me")["role"] == "Founder"
        assert ask("/api/state")["state"] == "no_server"
        ask("/api/act", {"action": "update"})
        wait("The server from Steam", lambda: ask("/api/state")["state"] == "stopped", 1500)
        from xkpal.core import catalog
        from xkpal.core.site.answers.world import CLOSED

        setShown = {dicOne["key"] for dicGroup in ask("/api/settings")["groups"] for dicOne in dicGroup["settings"]}
        setKnown = {objOne.strKey for objOne in catalog.SETTINGS} - CLOSED
        print(f"Not in this version: {sorted(setKnown - setShown)}. New in it: {sorted(setShown - setKnown)}.")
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
