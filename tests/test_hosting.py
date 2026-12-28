"""The programs a website needs: installing, going back, and the address on the internet they give."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import socket
import ssl
import stat
import sys
import tarfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

from conftest import Bench, until
from test_site_server import Open
from xkpal.core.hosting import front, kit, tunnel
from xkpal.core.hosting.door import DIRECT, QUICK, TUNNEL, Door
from xkpal.core.hosting.kit import Kit, KitError
from xkpal.core.hosting.makers import CADDY, CLOUDFLARED, Release
from xkpal.core.tasks import Task

# Plays Cloudflare's program: it says its version, makes tunnels, and says that it is ready.
PLAYS = """#!{python}
import json, pathlib, sys, time
strVersion, lstSaid = "{version}", sys.argv[1:]
pthHome = pathlib.Path(__import__("os").environ["HOME"])
if "--version" in lstSaid:
    print("cloudflared version " + strVersion + " (built today)")
elif "login" in lstSaid:
    print("https://dash.cloudflare.com/argotunnel?callback=1", flush=True)
    (pthHome / ".cloudflared").mkdir(exist_ok=True)
    (pthHome / ".cloudflared" / "cert.pem").write_text("the key")
elif "create" in lstSaid:
    pathlib.Path(lstSaid[lstSaid.index("--credentials-file") + 1]).write_text(
        json.dumps({{"TunnelID": "11111111-2222-3333-4444-555555555555"}})
    )
elif "route" in lstSaid:
    strName = lstSaid[-1]
    if strName.startswith("taken") and "--overwrite-dns" not in lstSaid:
        print("Failed to add route: An A, AAAA, or CNAME record with that host already exists.")
        sys.exit(1)
    print("Added CNAME " + strName + (".mine.com" if "other" in strName else "") + " which will route to this tunnel")
elif {broken}:
    print("ERR it broke")
    sys.exit(1)
else:
    if "--url" in lstSaid:
        print("INF |  https://four-nice-words-here.trycloudflare.com  |", flush=True)
    print("INF Registered tunnel connection connIndex=0", flush=True)
    time.sleep(600)
"""


def task() -> Task:
    """A job nobody watches."""
    return Task("Trying")


@pytest.fixture
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Publishes a version of Cloudflare's program. The app gets it as if it came from GitHub."""
    if sys.platform == "win32":
        pytest.skip("The stand-in is a script, which Windows does not start as a program.")
    dicNow: dict[str, Release] = {}
    dicFiles: dict[str, bytes] = {}

    def publish(strVersion: str, *, blnBroken: bool = False, strSays: str = "") -> None:
        """Puts out a new version."""
        bytProgram = PLAYS.format(python=sys.executable, version=strSays or strVersion, broken=blnBroken).encode()
        strUrl = f"https://github.com/cloudflare/cloudflared/{strVersion}/cloudflared-linux-amd64"
        dicFiles[strUrl] = bytProgram
        dicNow["now"] = Release(strVersion, strUrl, hashlib.sha256(bytProgram).hexdigest(), len(bytProgram))

    def fetch(strUrl: str, pthTarget: Path, _objTask: Task, **_dicMore: object) -> Path:
        """Stands in for the download."""
        pthTarget.parent.mkdir(parents=True, exist_ok=True)
        pthTarget.write_bytes(dicFiles[strUrl])
        return pthTarget

    monkeypatch.setattr(kit, "latest", lambda _objProgram, _strLine="": dicNow["now"])
    monkeypatch.setattr(kit, "download", fetch)
    monkeypatch.setattr(tunnel, "known", lambda strName: strName.endswith(".trycloudflare.com"))
    publish("2026.1.0")
    return publish


def test_a_new_version_is_tried_before_it_is_used(shop, tmp_path: Path) -> None:
    """One that does not start never replaces the one in use, and one that fails later can be undone."""
    objKit = Kit(tmp_path / "web")
    assert objKit.version(CLOUDFLARED) == ""
    assert objKit.install(CLOUDFLARED, task()) == "2026.1.0"
    pthFirst = objKit.file(CLOUDFLARED)
    assert pthFirst.stat().st_mode & stat.S_IXUSR
    shop("2026.2.0", strSays="something else")
    objKit.look()
    assert objKit.newer(CLOUDFLARED) == "2026.2.0"
    with pytest.raises(KitError, match="does not start here"):
        objKit.install(CLOUDFLARED, task())
    assert objKit.version(CLOUDFLARED) == "2026.1.0"
    assert not (pthFirst.parents[1] / "2026.2.0").exists()
    shop("2026.10.0")
    assert objKit.install(CLOUDFLARED, task()) == "2026.10.0"
    assert pthFirst.is_file()
    assert objKit.back(CLOUDFLARED) == "2026.1.0"
    assert objKit.newer(CLOUDFLARED) == "", "a version that failed is not offered again"
    assert objKit.back(CLOUDFLARED) == ""


def test_the_old_version_goes_when_the_new_one_works(shop, tmp_path: Path) -> None:
    """Not before, and what the program keeps for itself stays."""
    objKit = Kit(tmp_path / "web")
    objKit.install(CLOUDFLARED, task())
    (objKit.data(CLOUDFLARED) / "tunnel.json").write_text("{}")
    shop("2026.2.0")
    objKit.install(CLOUDFLARED, task())
    objKit.settle(CLOUDFLARED)
    assert {pthOne.name for pthOne in (tmp_path / "web" / "cloudflared").iterdir()} == {"2026.2.0", "data"}
    assert (objKit.data(CLOUDFLARED) / "tunnel.json").is_file()
    assert objKit.data(CLOUDFLARED).stat().st_mode & 0o077 == 0
    objKit.remove(CLOUDFLARED)
    assert not (tmp_path / "web" / "cloudflared").exists()


def test_packed_downloads(tmp_path: Path) -> None:
    """A zip and a tar, with and without a folder around everything."""
    for intAt, (strEnding, strInside) in enumerate(((".zip", "a/"), (".zip", ""), (".tar.gz", ""), (".tgz", "b/"))):
        pthMain = tmp_path / "source" / CADDY.strFile
        pthMain.parent.mkdir(exist_ok=True)
        pthMain.write_bytes(b"program")
        pthPacked = tmp_path / f"packed{intAt}"
        if strEnding == ".zip":
            with zipfile.ZipFile(pthPacked, "w") as filZip:
                filZip.write(pthMain, f"{strInside}{CADDY.strFile}")
        else:
            with tarfile.open(pthPacked, "w:gz") as filTar:
                filTar.add(pthMain, f"{strInside}{CADDY.strFile}")
        pthTarget = tmp_path / f"out{intAt}"
        kit._lay_out(pthPacked, f"https://example.com/caddy{strEnding}", pthTarget, CADDY)
        assert (pthTarget / CADDY.strFile).read_bytes() == b"program"


def test_names() -> None:
    """What people type becomes a name, and what cannot be one does not."""
    assert front.clean_name(" https://Palworld.Example.com/ ") == "palworld.example.com"
    assert front.clean_name("münchen.de") == "xn--mnchen-3ya.de"
    for strBad in ("", "localhost", "192.168.1.5", "a b.com", "x.com {\n admin", "-a.com", "a..com"):
        assert front.clean_name(strBad) == "", strBad


def test_connecting_a_domain(shop, tmp_path: Path) -> None:
    """The key for the whole domain is gone afterwards, and a name that is in use is never taken without asking."""
    objKit = Kit(tmp_path / "web")
    objKit.install(CLOUDFLARED, task())
    pthData = objKit.data(CLOUDFLARED)
    with pytest.raises(tunnel.NameTaken):
        tunnel.connect(objKit, "taken.example.com", task())
    assert not tunnel.connected(objKit)
    with pytest.raises(KitError, match="does not belong to the domain"):
        tunnel.connect(objKit, "palworld.other.com", task())
    tunnel.connect(objKit, "taken.example.com", task(), blnReplace=True)
    assert tunnel.connected(objKit)
    assert not (pthData / ".cloudflared" / "cert.pem").exists()
    lstWords = tunnel.command(objKit, {"taken.example.com": 1234})
    strSettings = (pthData / "settings.yml").read_text()
    assert lstWords[-1] == "run"
    assert "http://127.0.0.1:1234" in strSettings
    assert "taken.example.com" in strSettings


def test_a_version_that_does_not_work_goes_back(shop, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The address opens again with the version before, by itself."""
    monkeypatch.setattr("xkpal.core.hosting.door._PAUSES", (0.05,))
    objKit = Kit(tmp_path / "web")
    objKit.install(CLOUDFLARED, task())
    objDoor = Door(objKit, lambda: None)

    def works() -> bool:
        """Looks after it like the app does."""
        objDoor.tick()
        return bool(objDoor.address)

    try:
        objDoor.start(QUICK, "", 1234)
        until(works)
        assert objDoor.address == "https://four-nice-words-here.trycloudflare.com"
        shop("2026.2.0", blnBroken=True)
        assert objDoor.update(task()) == "2026.2.0"
        until(works)
        assert objKit.version(CLOUDFLARED) == "2026.1.0"
    finally:
        objDoor.stop()
    assert not objDoor.address


def test_a_name_that_nobody_finds(shop, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Cloudflare gives out names that never work. The app asks for others, and tells the last one anyway."""
    lstAsked: list[str] = []
    monkeypatch.setattr("xkpal.core.hosting.door._KNOWN", 0.2)
    monkeypatch.setattr(tunnel, "known", lambda strName: bool(lstAsked.append(strName)))
    objKit = Kit(tmp_path / "web")
    objKit.install(CLOUDFLARED, task())
    objDoor = Door(objKit, lambda: None)
    try:
        objDoor.start(QUICK, "", 1234)
        while not objDoor.address:
            assert objDoor._intOthers <= 2
            objDoor.tick()
            time.sleep(0.1)
            assert len(lstAsked) < 200
        assert objDoor._intOthers == 2
        assert objDoor.address == "https://four-nice-words-here.trycloudflare.com"
    finally:
        objDoor.stop()


def test_visitors_through_the_address(shop, bench: Bench, tmp_path: Path) -> None:
    """They come from anywhere, although the port is only for this computer, and count under their own address."""
    objOpened = Open(bench, tmp_path)
    Kit(bench.objEngine.objPaths.programs).install(CLOUDFLARED, task())
    bench.objEngine.settings.objSite.strDoor = QUICK
    bench.objEngine.objFeatures.sync()
    until(lambda: objOpened.part.objDoor.address and objOpened.server.intDoorPort)
    assert "Your website has a new address" in bench.titles()
    strName = objOpened.part.objDoor.strName

    def ask(strPath: str, **dicMore: str) -> tuple[int, bytes]:
        """Asks like Cloudflare's program does."""
        objLink = http.client.HTTPConnection("127.0.0.1", objOpened.server.intDoorPort, timeout=20)
        objLink.request("GET", strPath, headers={strOne.replace("_", "-"): strTwo for strOne, strTwo in dicMore.items()})
        objAnswer = objLink.getresponse()
        return objAnswer.status, objAnswer.read()

    dicVisitor = {"Host": strName, "X_Forwarded_For": "1.1.1.1, 203.0.113.9", "X_Forwarded_Proto": "https"}
    assert ask("/api/hello", **dicVisitor)[0] == 200
    assert ask("/api/hello", **{**dicVisitor, "Host": "evil.example.com"})[0] == 421
    assert ask("/api/hello", Host=strName)[0] == 403, "nobody gets in without saying for whom"
    assert ask("/api/hello", **{**dicVisitor, "X_Forwarded_For": "127.0.0.1"})[0] == 403
    # The other way in is as closed as before.
    assert objOpened.browser().ask("GET", "/api/hello", X_Forwarded_For="203.0.113.9")[0] == 403
    objOwner = objOpened.browser("owner")
    dicNow = objOwner.ask("GET", "/api/live?once=1")[1]
    assert "state" in dicNow
    bench.objEngine.settings.objSite.strDoor = ""
    bench.objEngine.objFeatures.sync()
    until(lambda: objOpened.server.open and not objOpened.server.intDoorPort)
    assert not objOpened.part.objDoor.address


def test_the_updates_page_and_the_daily_look(shop, bench: Bench, window, tmp_path: Path) -> None:
    """A newer version shows on the page, one click gets it, and once a day it comes by itself when that is on."""
    from PySide6.QtWidgets import QApplication

    objOpened = Open(bench, tmp_path)
    bench.objEngine.settings.objSite.strDoor = QUICK
    bench.objEngine.objFeatures.sync()

    def spin(fncReady) -> None:
        """Waits while the window goes on working."""
        until(lambda: (QApplication.processEvents(), fncReady())[1], 30)

    # Nothing was installed yet, like on a new computer with the old settings. The program comes by itself.
    spin(lambda: objOpened.part.objDoor.address)
    window.open("updates")
    wgtRow = window.page.dicPrograms[CLOUDFLARED]
    window.page.refresh()
    assert not wgtRow.isHidden()
    assert window.page.dicPrograms[CADDY].isHidden()
    shop("2026.2.0")
    objOpened.part.look_for_programs(blnInstall=False)
    window.page.refresh()
    assert "Version 2026.1.0. Version 2026.2.0 is out." in wgtRow.lblState.text()
    wgtRow.btnAct.click()
    spin(lambda: window.page._objTask is None and objOpened.part.objDoor.address)
    assert "Version 2026.2.0" in wgtRow.lblState.text()
    shop("2026.3.0")
    objOpened.part.look_for_programs(blnInstall=True)
    assert objOpened.part.objDoor.objKit.version(CLOUDFLARED) == "2026.3.0"


class _Hello(BaseHTTPRequestHandler):
    """Plays the website behind the address."""

    def do_GET(self) -> None:
        """Says hello."""
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"hello from here")


def _visit(strName: str) -> str:
    """What a visitor of a new address gets. Asks Cloudflare where it is, as GitHub's machines learn new names late."""
    objAsk = Request(
        f"https://cloudflare-dns.com/dns-query?name={strName}&type=A", headers={"Accept": "application/dns-json"}
    )
    with urlopen(objAsk, timeout=20) as objAnswer:
        lstPlaces = [dicOne["data"] for dicOne in json.load(objAnswer).get("Answer", []) if dicOne["type"] == 1]
    if not lstPlaces:
        raise OSError("nobody knows the name yet")
    with (
        socket.create_connection((lstPlaces[0], 443), 20) as objWire,
        ssl.create_default_context().wrap_socket(objWire, server_hostname=strName) as objLine,
    ):
        objLine.sendall(f"GET / HTTP/1.1\r\nHost: {strName}\r\nConnection: close\r\n\r\n".encode())
        return b"".join(iter(lambda: objLine.recv(4096), b"")).decode()


@pytest.mark.skipif(not os.environ.get("GITHUB_ACTIONS"), reason="needs the real internet")
def test_the_real_programs(tmp_path: Path) -> None:
    """Gets both from their makers, and opens a real address that leads to a website on this computer."""
    objKit = Kit(tmp_path / "web")
    for objProgram in (CADDY, CLOUDFLARED):
        assert objKit.install(objProgram, task()) == objKit.version(objProgram)
    objSite = HTTPServer(("127.0.0.1", 0), _Hello)
    threading.Thread(target=objSite.serve_forever, daemon=True).start()
    objDoor, strSaid, dblEnd = Door(objKit, lambda: None), "", time.monotonic() + 200
    try:
        objDoor.start(QUICK, "", objSite.server_port)
        while time.monotonic() < dblEnd and "hello" not in strSaid:
            time.sleep(1)
            objDoor.tick()
            if objDoor.address:
                try:
                    strSaid = _visit(objDoor.strName)
                except OSError as excError:
                    strSaid = str(excError)
        blnThere = "hello from here" in strSaid
        assert blnThere or not objDoor.strProblem, (strSaid, objDoor.strProblem, list(objDoor._objHelper.objLast))
    finally:
        objDoor.stop()
        objSite.shutdown()
    objKit.remove(CLOUDFLARED)
    assert not objKit.version(CLOUDFLARED), "nothing holds the file any more"
    if not blnThere:
        # The free addresses come without any promise. On some days a new one stays unknown for minutes.
        pytest.skip(f"Cloudflare gave no address that works. {strSaid}")


def test_the_settings_of_caddy(shop, tmp_path: Path) -> None:
    """The name and the port are in them, and nobody else can change them while it runs."""
    objKit = Kit(tmp_path / "web")
    pthFile = tmp_path / "web" / "caddy" / "2.0.0" / CADDY.strFile
    pthFile.parent.mkdir(parents=True)
    pthFile.write_bytes(b"")
    objKit._keep(CADDY, {"version": "2.0.0"})
    front.command(objKit, CADDY, {"play.example.com": 4321})
    strText = (objKit.data(CADDY) / "Caddyfile").read_text()
    assert "admin off" in strText
    assert "play.example.com {" in strText
    assert "127.0.0.1:4321" in strText
    assert {DIRECT, TUNNEL, QUICK} == {"direct", "tunnel", "quick"}
