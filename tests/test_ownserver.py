"""A web server that the user runs: the settings to copy into it, tried in the real programs, and the way they lead to."""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import Bench, free_port, until
from test_site_server import Open
from test_webservers import website  # noqa: F401  (a website that says what it was asked)
from test_websites_feature import _website
from xkpal.core.hosting import ownserver
from xkpal.core.hosting.door import OWN
from xkpal.core.hosting.front import apache_parts
from xkpal.core.tasks import Task

NAME = "play.example.com"
# A path with a space and a slash that is not one, because web servers like to change both.
PATH = "/files/a%20b%2Fc.txt?name=x%26y&more=1"


def ask(intPort: int, strPath: str = PATH, **dicMore: str) -> tuple[int, bytes]:
    """Asks a port on this computer like somebody from the internet does."""
    objLink = http.client.HTTPConnection("127.0.0.1", intPort, timeout=20)
    objLink.request(
        "GET", strPath, headers={"Host": NAME, **{strOne.replace("_", "-"): strTwo for strOne, strTwo in dicMore.items()}}
    )
    objAnswer = objLink.getresponse()
    return objAnswer.status, objAnswer.read()


def arrived(intPort: int) -> None:
    """The website gets the right name, the visitor's real address and the path as it was typed."""

    def answers() -> bool:
        """The program needs a moment to start."""
        with contextlib.suppress(OSError):
            return ask(intPort)[0] == 200
        return False

    until(answers, 30)
    dicGot = json.loads(ask(intPort, X_Forwarded_For="6.6.6.6", X_Forwarded_Proto="https")[1])
    assert dicGot["path"] == PATH
    assert dicGot["host"].partition(":")[0] == NAME
    assert dicGot["x-forwarded-for"].rpartition(",")[2].strip().startswith("127.0.0.1"), (
        "what a visitor says about itself does not count"
    )
    assert dicGot["x-forwarded-proto"] == "http"


def _start(strServer: str, strText: str, intPort: int, pthHere: Path) -> list[str]:
    """What starts one of the programs with these settings on another port."""
    pthProgram, pthSettings = Path(shutil.which(strServer.replace("apache", "apache2")) or ""), pthHere / "settings"
    if strServer == "caddy":
        pthSettings.write_text(
            f"{{\n\tadmin off\n\tauto_https off\n}}\n{strText.replace(f'{NAME} {{', f'http://{NAME}:{intPort} {{')}"
        )
        return [str(pthProgram), "run", "--config", str(pthSettings), "--adapter", "caddyfile"]
    strText = strText.replace("listen 80;", f"listen {intPort};").replace("    listen [::]:80;\n", "")
    if strServer == "nginx":
        strTemps = "".join(
            f"{strOne}_temp_path {pthHere}/{strOne};\n" for strOne in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi")
        )
        pthSettings.write_text(
            f"daemon off;\npid {pthHere}/pid;\nerror_log stderr;\nevents {{}}\nhttp {{\naccess_log off;\n{strTemps}{strText}\n}}\n"
        )
        return [str(pthProgram), "-c", str(pthSettings), "-e", "stderr"]
    strParts = apache_parts(pthProgram, ("unixd", "authn_core", "authz_core", "headers", "proxy", "proxy_http"))
    pthSettings.write_text(
        f'ServerRoot "{pthHere}"\n{strParts}\nPidFile "{pthHere}/pid"\nServerName localhost\nErrorLog "/dev/stderr"\n'
        f"Listen {intPort}\n{strText.replace('*:80', f'*:{intPort}')}"
    )
    return [str(pthProgram), "-f", str(pthSettings), "-D", "FOREGROUND"]


@pytest.mark.parametrize("strServer", ["caddy", "nginx", "apache"])
def test_the_real_programs_understand_it(strServer: str, website: int, tmp_path: Path) -> None:  # noqa: F811
    """Each one starts with the text as the app gives it, and passes visitors on as the app wants it."""
    if sys.platform != "linux" or not shutil.which(strServer.replace("apache", "apache2")):
        pytest.skip(f"{strServer} is not here")
    intPort = free_port()
    lstWords = _start(strServer, ownserver.text_for(strServer, {NAME: website}), intPort, tmp_path)
    objProgram = subprocess.Popen(lstWords)
    try:
        arrived(intPort)
    finally:
        objProgram.terminate()
        objProgram.wait(20)


@pytest.mark.skipif(
    sys.platform != "win32" or not os.environ.get("GITHUB_ACTIONS"), reason="changes the web server of Windows"
)
def test_the_web_server_of_windows_understands_it(website: int, tmp_path: Path) -> None:  # noqa: F811
    """The text is a script. It turns on what IIS needs, and makes a site of its own there."""
    lstShell = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass"]
    subprocess.run(
        [*lstShell, "-Command", "Install-WindowsFeature Web-Server -IncludeManagementTools; Start-Service W3SVC"], check=True
    )
    subprocess.run(["choco", "install", "urlrewrite", "iis-arr", "-y", "--no-progress"], check=True)
    intPort = free_port()
    pthScript = tmp_path / "settings.ps1"
    pthScript.write_text(ownserver.text_for("iis", {NAME: website}).replace("-Port 80 ", f"-Port {intPort} "), "utf-8")
    for _intTime in range(2):  # A second time does no harm.
        objSaid = subprocess.run([*lstShell, "-File", str(pthScript)], capture_output=True, text=True, check=False)
        assert objSaid.returncode == 0 and not objSaid.stderr.strip(), objSaid.stdout + objSaid.stderr
    arrived(intPort)


def test_every_name_is_in_the_text() -> None:
    """Several websites come out as several parts, each with its port."""
    for strServer, _strName in ownserver.SERVERS:
        strText = ownserver.text_for(strServer, {"a.example.com": 8600, "b.example.com": 8601})
        assert all(strOne in strText for strOne in ("a.example.com", "b.example.com", "127.0.0.1:8600", "127.0.0.1:8601"))
        assert ownserver.certificate_words(strServer, ["a.example.com"])


def test_the_control_panel_behind_it(bench: Bench, tmp_path: Path) -> None:
    """Nothing is installed. The port stays the same, because the other web server has it in its settings."""
    objOpened = Open(bench, tmp_path)
    objOptions = bench.objEngine.settings.objSite
    objOpened.part.set_address(OWN, NAME, Task("Opening the address"))
    until(lambda: objOpened.server.intDoorPort == objOptions.intOwnPort)
    assert objOpened.part.objDoor.address == f"https://{NAME}"
    dicVisitor = {"X_Forwarded_For": "203.0.113.9:50123", "X_Forwarded_Proto": "https"}  # IIS adds the port.
    assert ask(objOptions.intOwnPort, "/api/hello", **dicVisitor)[0] == 200
    assert ask(objOptions.intOwnPort, "/api/hello")[0] == 403, "nobody gets in without saying for whom"
    assert ask(objOptions.intOwnPort, "/api/hello", **{**dicVisitor, "Host": "evil.example.com"})[0] == 421
    intPort = objOptions.intOwnPort
    objOptions.intPerMinute += 1
    objOptions.strTitle = "Another title"
    objOpened.part.stop()
    objOpened.part.start()
    until(lambda: objOpened.server.intDoorPort == intPort)
    objOpened.part.tick(0.0)
    assert objOpened.part.objDoor.address == f"https://{NAME}"
    objOpened.part.set_address("", "", Task("Opening the address"))
    until(lambda: objOpened.server.open and not objOpened.server.intDoorPort)
    assert not objOpened.part.objDoor.address


def test_a_port_that_is_taken_is_named(bench: Bench, tmp_path: Path) -> None:
    """The words name the port that is in the way, not the other one."""
    import socket

    objOpened = Open(bench, tmp_path)
    with socket.create_server(("127.0.0.1", 0)) as sckTaken:
        objOptions = bench.objEngine.settings.objSite
        objOptions.strDoor, objOptions.strDoorName, objOptions.intOwnPort = OWN, NAME, sckTaken.getsockname()[1]
        objOpened.part.stop()
        objOpened.part.start()
        until(lambda: objOpened.part.strProblem)
        assert str(objOptions.intOwnPort) in objOpened.part.strProblem


def test_websites_behind_it(bench: Bench, tmp_path: Path) -> None:
    """Their names count as they are, and the app opens nothing for them."""
    bench.enable("websites")
    until(lambda: bench.objEngine.objFeatures.get("websites"))
    objWork = bench.objEngine.objFeatures.get("websites")
    objSite = _website(tmp_path / "one", strAddress="www.example.com")
    objSite.blnOn = False
    objWork.options.lstSites.append(objSite)
    assert objWork.way_needs(OWN) == []
    objWork.set_way(OWN, Task("Getting ready"))
    assert (objWork.options.strWay, objWork.names()) == (OWN, {})
    assert objWork.address(objSite) == "https://www.example.com"
    assert objWork.next_port() != bench.objEngine.settings.objSite.intOwnPort
    objSite.intPort = bench.objEngine.settings.objSite.intOwnPort
    assert "already used" in objWork.why_not(objSite)


def test_the_window_with_the_text(window) -> None:
    """Another web server changes the text at once, and Copy takes it."""
    from PySide6.QtGui import QGuiApplication

    from xkpal.ui.ownserver import OwnServer

    frmText = OwnServer(window, {NAME: 8481})
    frmText.cboServer.setCurrentIndex(frmText.cboServer.findData("nginx"))
    assert frmText.txtSettings.toPlainText() == ownserver.text_for("nginx", {NAME: 8481})
    frmText.cboServer.setCurrentIndex(frmText.cboServer.findData("iis"))
    frmText.btnGo.click()
    assert QGuiApplication.clipboard().text() == ownserver.text_for("iis", {NAME: 8481})
    assert frmText.btnGo.text() == "Copied"
