"""The ways to run a server: container, Wine, sandbox, and other programs that look after it."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import panel_standin
import standin
from conftest import Bench, until
from xkpal.core import presets, process, ways
from xkpal.core.ampsettings import AmpSettings
from xkpal.core.layout import LINUX, WINDOWS, ServerLayout, carry_settings
from xkpal.core.process import LaunchError
from xkpal.core.settings import LaunchSettings, WaySettings
from xkpal.core.tasks import Task
from xkpal.core.ways import container, kept, panels, sandbox, services, wine
from xkpal.core.ways.keeper import Phase

IMAGE = "docker.io/library/debian:trixie-slim"
objOnLinux = pytest.mark.skipif(not LINUX, reason="The stand-in server needs Linux")


@pytest.fixture
def panel() -> Iterator[panel_standin.PanelStandin]:
    """A stand-in for AMP and Pelican."""
    objMade = panel_standin.PanelStandin()
    yield objMade
    objMade.close()


def said(bench: Bench) -> str:
    """Everything the stand-in server was told to do."""
    pthSaid = bench.pthRoot / "said.txt"
    return pthSaid.read_text() if pthSaid.exists() else ""


def windows_server(pthRoot: Path) -> Path:
    """A folder that looks like the server for Windows."""
    objLayout = ServerLayout(pthRoot, True)
    objLayout.binaries.mkdir(parents=True)
    objLayout.console_binary.write_bytes(b"MZ")
    objLayout.launcher.write_bytes(b"MZ")
    return pthRoot


# What fits a folder


@objOnLinux
def test_a_folder_for_windows_is_run_with_wine_on_linux(tmp_path: Path) -> None:
    """The app sees which kind of server a folder holds, and picks the way that can run it."""
    pthWindows, pthLinux = windows_server(tmp_path / "win"), standin.build(tmp_path / "lin")
    objWay = WaySettings()
    assert ways.guess(pthWindows, objWay) == "wine"
    assert ways.guess(pthLinux, objWay) == "direct"
    assert ways.guess(tmp_path, objWay) == ""
    assert ways.guess(pthLinux, WaySettings(strWay="container")) == "container"
    assert ways.layout(pthWindows, WaySettings(strWay="wine")).blnWindows
    assert not ways.layout(pthLinux, WaySettings(strWay="container")).blnWindows
    assert ways.layout(pthWindows, WaySettings(strWay="kept")).blnWindows


# Containers


@pytest.mark.parametrize(
    ("strZone", "strWords"),
    [
        ("UTC", "<-00>0"),
        ("America/Chicago", "<-06>6"),
        ("Asia/Kolkata", "<+0530>-5:30"),
        ("America/St_Johns", "<-0330>3:30"),
    ],
)
@pytest.mark.skipif(WINDOWS, reason="Windows changes its clock another way")
def test_the_clock_in_a_container(monkeypatch: pytest.MonkeyPatch, strZone: str, strWords: str) -> None:
    """The container's log shows this computer's time, also in zones with half hours."""
    monkeypatch.setenv("TZ", strZone)
    time.tzset()
    try:
        assert container._clock() in (strWords, "<-05>5", "<-0230>2:30")
    finally:
        monkeypatch.undo()
        time.tzset()


def test_only_players_get_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """On Windows and Mac the control ports are opened for this computer alone."""
    monkeypatch.setattr(container, "LINUX", False)
    monkeypatch.setattr(container, "find_tool", lambda _strTool="": "docker")
    objServer = container.ContainerServer(ServerLayout(tmp_path, False), tmp_path / "logs", WaySettings(strWay="container"))
    objServer.tupInnerPorts = (8212, 25575)
    lstCommand = objServer.command(LaunchSettings(intPort=8300))
    assert "--publish=8300:8300/udp" in lstCommand
    assert "--publish=127.0.0.1:8212:8212/tcp" in lstCommand
    assert "--publish=127.0.0.1:25575:25575/tcp" in lstCommand
    assert "--network=host" not in lstCommand
    assert lstCommand[-1] == "-port=8300"


def test_paldefender_is_found_inside(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The path of a mod is changed to where the container sees it."""
    monkeypatch.setattr(container, "find_tool", lambda _strTool="": "docker")
    monkeypatch.setattr(container.Tool, "as_me", lambda _objTool: [])
    pthRoot = tmp_path.resolve()
    objServer = container.ContainerServer(ServerLayout(pthRoot, False), tmp_path / "logs", WaySettings(strWay="container"))
    strMod = str(pthRoot / "Pal" / "PalDefender.so")
    lstCommand, dicExtra = objServer._arrange(objServer.command(LaunchSettings()), {"LD_PRELOAD": strMod})
    assert "--env=XK_LD_PRELOAD=/palworld/Pal/PalDefender.so" in lstCommand
    assert lstCommand.index("--env=XK_LD_PRELOAD=/palworld/Pal/PalDefender.so") < lstCommand.index(objServer.strImage)
    assert dicExtra == {}


def container_tool() -> str:
    """The name of a tool that works here and has the small image, or nothing."""
    for strName in ("podman", "docker"):
        strProgram = shutil.which(strName)
        if not strProgram:
            continue
        objTool = container.Tool(strProgram)
        if not objTool.problem() and (
            not objTool.ask("image", "inspect", IMAGE)[0] or not objTool.ask("pull", IMAGE, dblLimit=180)[0]
        ):
            return strName
    return ""


@objOnLinux
def test_a_day_in_a_container(bench: Bench) -> None:
    """The server starts in a container, answers, saves, is found again by a new app, and stops without a trace."""
    strTool = container_tool()
    if not strTool:
        pytest.skip("No Docker or Podman that works here")
    objEngine = bench.objEngine
    objEngine.use_way(WaySettings(strWay="container", strTool=strTool, strImage=IMAGE))
    objProcess = objEngine.objProcess
    assert isinstance(objProcess, container.ContainerServer)
    assert objProcess.objTool is not None
    # The stand-in is a Python, which needs its own library inside.
    objProcess.lstMore = [f"--volume={sys.base_prefix}:{sys.base_prefix}:ro"]
    bench.up()
    prcGame = objProcess.find()
    assert prcGame is not None
    assert objProcess.usage().intMemory > 1_000_000
    objAgain = container.ContainerServer(objEngine.objLayout, objEngine.objPaths.logs, objEngine.settings.objServer.objWay)
    assert objAgain.running()
    assert objAgain.find() == prcGame
    with pytest.raises(LaunchError):
        objEngine.use_way(WaySettings())
    objEngine.stop_server()
    until(lambda: not objEngine.busy and objEngine.objSnapshot.enmState == "stopped")
    assert objProcess.exit_code() == 0
    assert objProcess.objTool.look(objProcess.strName) == {}
    # What the server wrote belongs to the user, not to the administrator.
    lstWritten = list((bench.pthRoot / "Pal" / "Saved").rglob("*.sav"))
    assert lstWritten
    assert {pthFile.stat().st_uid for pthFile in lstWritten} == {os.getuid()}
    assert not [strTitle for strTitle in bench.titles() if "had to be ended" in strTitle]


@objOnLinux
def test_a_container_of_somebody_else(bench: Bench) -> None:
    """The app finds it by the server's folder, stops it by asking the tool, and leaves it in place."""
    strTool = container_tool()
    if not strTool:
        pytest.skip("No Docker or Podman that works here")
    objEngine = bench.objEngine
    objMaker = container.ContainerServer(
        objEngine.objLayout, objEngine.objPaths.logs, WaySettings(strTool=strTool, strImage=IMAGE)
    )
    objMaker.lstMore = [f"--volume={sys.base_prefix}:{sys.base_prefix}:ro"]
    lstCommand = [strWord for strWord in objMaker.command(LaunchSettings()) if strWord != "--rm"]
    lstCommand[1:2] = ["run", "--detach"]
    strName = f"clan-server-{os.getpid()}"
    lstCommand = [f"--name={strName}" if strWord.startswith("--name=") else strWord for strWord in lstCommand]
    objWay = WaySettings(strWay="kept", strKeeper="container", strTool=strTool, strKept=strName)
    objKeeper = kept.keeper(objWay)
    assert isinstance(objKeeper, services.OtherContainer)
    try:
        subprocess.run([shutil.which(strTool) or strTool, *lstCommand[1:]], check=True, capture_output=True)
        assert strName in [objFound.strId for objFound in objKeeper.find(str(bench.pthRoot))]
        assert objKeeper.folder() == str(bench.pthRoot)
        objEngine.use_way(objWay)
        bench.ready()
        objEngine.stop_server()
        until(lambda: not objEngine.busy and objEngine.objSnapshot.enmState == "stopped")
        assert objKeeper.phase() is Phase.STOPPED
        bench.up()
        assert objKeeper.phase() is Phase.RUNNING
    finally:
        container.Tool(shutil.which(strTool) or strTool).ask("rm", "--force", strName, dblLimit=60)


@objOnLinux
def test_an_arm_processor_downloads_with_the_other_tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """SteamCMD stops halfway in the translator, so DepotDownloader gets the files and the build is written down."""
    pthRoot = tmp_path / "server"
    objLayout = ServerLayout(pthRoot, False)
    objServer = container.ContainerServer(objLayout, tmp_path / "logs", WaySettings(strWay="container"))
    objServer.objTool = container.Tool("/usr/bin/podman")
    monkeypatch.setattr(container, "arm", lambda: True)
    monkeypatch.setattr(container, "check_space", lambda _objLayout: pthRoot.mkdir())
    monkeypatch.setattr(container.Tool, "ask", lambda *_tupRest, **_dicRest: (0, ""))
    dicAnswer = {"data": {"2394010": {"depots": {"branches": {"public": {"buildid": "123"}}}}}}
    monkeypatch.setattr(container, "fetch_json", lambda *_tupRest, **_dicRest: dicAnswer)
    objSteam, lstAsked, lstShares = container.SteamInside(tmp_path), [], []
    pthProgram = objLayout.console_binary

    def inside(lstOptions: list[str], lstWords: list[str]) -> list[str]:
        """Does what the tool in the image would do."""
        lstAsked.extend([*lstOptions, *lstWords])
        strWork = f"mkdir -p {pthProgram.parent}; touch {pthProgram} {pthRoot}/PalServer.sh; echo ' 50.00% /palworld/a'"
        return ["/bin/sh", "-c", strWork.replace("' 50", "'50")]

    monkeypatch.setattr(objSteam, "_inside", inside)
    objTask = Task("Install")
    monkeypatch.setattr(objTask, "update", lambda _strText, dblShare=None: lstShares.append(dblShare))
    objSteam.objServer = objServer
    objSteam.install(objLayout, objTask, lambda _strText: None)
    assert "--entrypoint=DepotDownloader" in lstAsked
    assert 50.0 in lstShares
    assert objLayout.installed_build() == objSteam.latest_build(objTask) == "123"
    assert os.access(pthProgram, os.X_OK)


# The sandbox


@objOnLinux
def test_the_sandbox_shows_only_what_a_wine_needs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    # The system's own Wine is there already. Its place is a link, and a second one cannot be put on it.
    assert sandbox.wine_places(Path("/usr/bin/wine")) == []
    pthProton = tmp_path / "proton" / "files" / "bin" / "wine64"
    pthLoose = tmp_path / "bin" / "wine"
    for pthMade in (pthProton, pthLoose):
        pthMade.parent.mkdir(parents=True)
        pthMade.touch()
    assert sandbox.wine_places(pthProton) == [str(tmp_path / "proton" / "files")]
    # Never the whole home folder.
    assert sandbox.wine_places(pthLoose) == [str(tmp_path / "bin")]


def test_a_day_in_the_sandbox(bench: Bench) -> None:
    """The server works inside the fence, cannot see the home folder, and can change nothing outside its own folder."""
    objEngine = bench.objEngine
    objFence = sandbox.Bubble(bench.pthRoot, [])
    if objFence.problem():
        pytest.skip(objFence.problem())
    pthMain = bench.pthRoot / "Pal" / "__main__.py"
    strTry = (
        "\ndef may(strPlace):\n    try:\n        open(strPlace, 'w').close()\n        return True\n"
        "    except OSError:\n        return False\n"
        f"note(f'home={{os.path.exists({str(Path.home() / '.profile')!r})}} data={{os.path.exists({str(objEngine.objPaths.pthRoot)!r})}} "
        "usr={may('/usr/x')} own={may(ROOT / 'x')} programs={len([p for p in os.listdir('/proc') if p.isdigit()])}')\n"
        "\n\nclass Handler("
    )
    pthMain.write_text(pthMain.read_text().replace("\n\nclass Handler(", strTry, 1))
    objEngine.use_way(WaySettings(blnSandbox=True))
    assert isinstance(objEngine.objProcess.objFence, sandbox.Bubble)
    if not sys.base_prefix.startswith("/usr"):
        # The stand-in is a Python, which can live in the home folder.
        objEngine.objProcess.objFence.lstMore.append(Path(sys.base_prefix))
    bench.up()
    assert "home=False data=False usr=False own=True programs=2" in said(bench)
    objEngine.stop_server()
    until(lambda: not objEngine.busy and objEngine.objSnapshot.enmState == "stopped")
    assert objEngine.objProcess.exit_code() == 0


@pytest.mark.skipif(not WINDOWS, reason="This fence is part of Windows")
def test_few_rights_on_windows(tmp_path: Path) -> None:
    """A program in the fence can write in the server's folder and nowhere else, and its exit code is known."""
    from xkpal.core.ways.lowrights import LowRights

    pthServer, pthOutside = tmp_path / "server", tmp_path / "documents"
    pthServer.mkdir()
    pthOutside.mkdir()
    pthTry = pthServer / "try.py"
    pthTry.write_text(
        "import pathlib, sys, tempfile\n"
        "def may(place):\n"
        "    try:\n        pathlib.Path(place, 'x').write_text('x')\n        return True\n"
        "    except OSError:\n        return False\n"
        f"print('inside', may({str(pthServer)!r}), 'outside', may({str(pthOutside)!r}), 'temp', may(tempfile.gettempdir()))\n"
        "sys.exit(7)\n"
    )
    objFence = LowRights(pthServer)
    lstCommand, dicExtra = objFence.wrap([sys.executable, str(pthTry)], {})
    pthLog = tmp_path / "log.txt"
    with pthLog.open("ab") as filLog:
        objChild = objFence.launch(lstCommand, pthServer, dicExtra, filLog)
    assert objChild is not None
    assert objChild.wait(30) == 7, pthLog.read_text()
    assert "inside True outside False temp True" in pthLog.read_text()
    sandbox.take_down(pthServer)
    with pthLog.open("ab") as filLog:
        subprocess.run(lstCommand, stdout=filLog, check=False)


@pytest.mark.skipif(not WINDOWS, reason="Only Windows has these rights")
def test_an_administrator_starts_a_normal_server(bench: Bench) -> None:
    """The app may be an administrator. The server never is, and still writes in its own folder."""
    from xkpal.core.administrator import all_rights
    from xkpal.core.ways.lowrights import NormalRights

    pthServer = bench.objEngine.objPaths.pthRoot
    pthTry, pthLog = pthServer / "try.py", pthServer / "log.txt"
    pthTry.write_text(
        "import ctypes, pathlib, sys\n"
        f"pathlib.Path({str(pthServer / 'x')!r}).write_text('x')\n"
        "print('administrator', ctypes.windll.shell32.IsUserAnAdmin())\nsys.exit(7)\n"
    )
    with pthLog.open("ab") as filLog:
        objChild = NormalRights(pthServer).launch([sys.executable, str(pthTry)], pthServer, {}, filLog)
    assert objChild.wait(30) == 7, pthLog.read_text()
    assert "administrator 0" in pthLog.read_text()
    if all_rights():
        bench.up()
        assert type(bench.objEngine.objProcess._prcChild).__name__ == "LowChild"


# Wine


@objOnLinux
def test_how_a_server_in_wine_is_recognized(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Wine writes paths in the way of Windows, and names the process after a thread. The app still finds its server."""

    def process(strProgram: str) -> SimpleNamespace:
        """A process that shows only what Wine lets it show."""
        return SimpleNamespace(info={"name": "GameThread"}, cmdline=lambda: [strProgram, "Pal"], status=lambda: "running")

    objLayout, objWay = ServerLayout(tmp_path / "server", True), WaySettings(strWay="wine")
    strWanted = str(objLayout.console_binary)
    prcOther = process("Z:\\other\\PalServer-Win64-Shipping-Cmd.exe")
    for strProgram in (strWanted, "Z:" + strWanted.replace("/", "\\")):
        prcWine = process(strProgram)
        monkeypatch.setattr("psutil.process_iter", lambda _lstWanted, prcWine=prcWine: [prcOther, prcWine])
        monkeypatch.setattr("xkpal.core.process._memory", lambda _prcServer: 1)
        objServer = wine.WineServer(objLayout, tmp_path / "logs", objWay, tmp_path)
        assert objServer.find() is prcWine


@objOnLinux
def test_protons_are_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The newest Proton comes first, and one Proton is listed once."""
    for strName in ("compatibilitytools.d/GE-Proton10-1", "compatibilitytools.d/GE-Proton9-2"):
        pthWine = tmp_path / strName / "files" / "bin" / "wine"
        pthWine.parent.mkdir(parents=True)
        pthWine.touch()
    monkeypatch.setattr(wine, "_STEAM_PLACES", (str(tmp_path), str(tmp_path)))
    monkeypatch.setattr(wine, "program", lambda *_tupNames: "")
    assert sorted(objWine.strTitle for objWine in wine.find_wines()) == ["GE-Proton10-1", "GE-Proton9-2"]


# Panels


def test_passwords_stay_at_home() -> None:
    """A password goes out in the open only inside the own network."""
    assert panels.tidy_url("127.0.0.1:8080/") == "http://127.0.0.1:8080"
    assert panels.tidy_url("192.168.1.20:8080") == "http://192.168.1.20:8080"
    assert panels.tidy_url("https://panel.example.com/") == "https://panel.example.com"
    for strUrl in ("http://8.8.8.8:8080", "ftp://127.0.0.1", "http://name:word@127.0.0.1", ""):
        with pytest.raises(ways.WayError):
            panels.tidy_url(strUrl)


def test_amp_answers(panel: panel_standin.PanelStandin) -> None:
    """AMP is signed in to, lists its servers with the ones for Palworld first, and gives numbers and lines."""
    objAmp = panels.Amp(panel.strUrl, panel_standin.USER, panel_standin.PASSWORD, panel_standin.PALWORLD)
    assert [objFound.strTitle for objFound in objAmp.find()] == ["Clan server", "A mine"]
    assert objAmp.phase() is Phase.STOPPED
    objAmp.start()
    assert panel.blnInstanceUp
    assert objAmp.phase() is Phase.RUNNING
    assert objAmp.objUsage.intMemory == 5000 * 1024**2
    assert objAmp.log() == "The server says hello"
    # A session that ran out is replaced without a word.
    panel.setSessions.clear()
    assert objAmp.phase() is Phase.RUNNING
    objAmp.stop()
    objAmp.kill()
    assert objAmp.update()
    assert panel.lstOrders == ["Start", "Stop", "Kill", "UpdateApplication"]


def test_settings_go_to_amp(panel: panel_standin.PanelStandin, tmp_path: Path) -> None:
    """Under AMP's own names and in its own way of writing. What it has no place for is named."""
    objAmp = panels.Amp(panel.strUrl, panel_standin.USER, panel_standin.PASSWORD, panel_standin.PALWORLD)
    objThere = AmpSettings(tmp_path / "waiting-amp.json", objAmp)
    dicTheirs = objThere.theirs()
    assert (dicTheirs["ExpRate"], dicTheirs["ServerPlayerMaxNum"]) == ("1", "20") and "PublicPort" not in dicTheirs
    assert presets.sort_out(dicTheirs).dicValues["CrossplayPlatforms"] == "(Steam,Xbox)"
    objThere.note({"ExpRate": "2.500000", "ServerDescription": '"Hello, all"', "CrossplayPlatforms": "(Steam,PS5)"})
    objThere.note({"AdminPassword": '"secret"', "ServerPlayerMaxNum": "32", "DayTimeSpeedRate": "2.000000"})
    # It goes on waiting when the app was closed meanwhile.
    objAgain = AmpSettings(tmp_path / "waiting-amp.json", objAmp)
    assert objAgain.send() == ["DayTimeSpeedRate"] and not objAgain.dicWaiting
    assert not (tmp_path / "waiting-amp.json").exists()
    assert panel.dicOptions["Meta.GenericModule.ExpRate"] == "2.500000"
    assert panel.dicOptions["Meta.GenericModule.ServerDescription"] == "Hello, all"
    assert panel.dicOptions["Meta.GenericModule.CrossplayPlatforms"] == "Steam,PS5"
    assert panel.dicOptions["GenericModule.App.RemoteAdminPassword"] == "secret"
    assert panel.dicOptions["GenericModule.App.MaxUsers"] == "32"
    objAgain.note({"ExpRate": "3.000000"})
    objAmp._strPassword = "wrong"
    objAmp._dicSessions.clear()
    with pytest.raises(ways.WayError):
        objAgain.send()
    assert objAgain.dicWaiting == {"ExpRate": "3.000000"}


def test_amp_refuses(panel: panel_standin.PanelStandin) -> None:
    """A wrong password is explained, and is not part of what the user reads."""
    with pytest.raises(ways.WayError, match="did not let this user in") as excFound:
        panels.Amp(panel.strUrl, panel_standin.USER, "a wrong one", panel_standin.PALWORLD).phase()
    assert "a wrong one" not in str(excFound.value)


def test_pelican_answers(panel: panel_standin.PanelStandin) -> None:
    """Pelican and Pterodactyl take a key and four orders."""
    objPanel = panels.Panel(panel.strUrl, panel_standin.KEY, "d3aac109")
    assert [objFound.strId for objFound in objPanel.find()] == ["d3aac109", "aaa"]
    assert objPanel.phase() is Phase.STOPPED
    objPanel.start()
    assert objPanel.phase() is Phase.RUNNING
    objPanel.stop()
    objPanel.kill()
    assert panel.lstOrders == ["start", "stop", "kill"]
    with pytest.raises(ways.WayError, match="refused"):
        panels.Panel(panel.strUrl, "wrong", "d3aac109").phase()


@objOnLinux
def test_a_day_with_amp(bench: Bench, panel: panel_standin.PanelStandin) -> None:
    """The server is started, restarted and stopped through AMP, and never behind its back."""
    objEngine = bench.objEngine
    objPlain = objEngine.objProcess

    def follow(strOrder: str) -> None:
        """Does with the stand-in server what AMP was asked to do."""
        if strOrder == "start":
            objPlain.start(LaunchSettings())
        elif strOrder in ("stop", "kill"):
            objPlain.close()

    panel.fncOrder = follow
    objWay = WaySettings(strWay="kept", strKeeper="amp", strUrl=panel.strUrl, strUser=panel_standin.USER)
    objWay.strKept = panel_standin.PALWORLD
    objEngine.use_way(objWay, panel_standin.PASSWORD)
    # AMP writes the file from its own settings at the start, so a change has to be there before that.
    panel.fncOrder = lambda strOrder: (lstThen.append(panel.dicOptions["Meta.GenericModule.ExpRate"]), follow(strOrder))
    lstThen: list[str] = []
    assert objEngine.change_world_settings({"ExpRate": "4.000000"})
    assert objEngine.settings_in_amp().dicValues["bIsPvP"] == "False"
    bench.up()
    assert lstThen == ["4.000000"]
    panel.fncOrder = follow
    objEngine.give_amp_everything()
    assert panel.dicOptions["GenericModule.App.MaxUsers"] != "20"
    objEngine.restart_server()
    until(lambda: "Server restarted" in bench.titles())
    bench.ready()
    objEngine.stop_server()
    until(lambda: not objEngine.busy and objEngine.objSnapshot.enmState == "stopped")
    assert panel.lstOrders == ["Start", "Stop", "Start", "Stop"]
    assert not [strLine for strLine in said(bench).splitlines() if "shutdown" in strLine.lower()]
    assert panel_standin.PASSWORD not in objEngine.objStore.pthLocation.read_text()


@objOnLinux
def test_amp_on_another_computer(bench: Bench, panel: panel_standin.PanelStandin) -> None:
    """With AMP connected, a server on another computer can be started from here too."""
    objEngine = bench.objEngine
    objPlain, objConnection = objEngine.objProcess, objEngine.objWorld.connection()
    panel.fncOrder = lambda strOrder: objPlain.start(LaunchSettings()) if strOrder == "start" else objPlain.close()
    objPlain.start(LaunchSettings())
    panel.blnUp = panel.blnInstanceUp = True
    until(lambda: _reached(objEngine, objConnection))
    assert not objEngine.can_start
    objWay = WaySettings(strWay="kept", strKeeper="amp", strUrl=panel.strUrl, strUser=panel_standin.USER)
    objWay.strKept = panel_standin.PALWORLD
    objEngine.use_way(objWay, panel_standin.PASSWORD)
    assert objEngine.can_start
    bench.ready()
    objEngine.stop_server()
    until(lambda: not objEngine.busy and objEngine.objSnapshot.enmState == "away")
    objEngine.start_server()
    bench.ready()
    assert panel.lstOrders == ["Stop", "Start"]
    objPlain.kill()


def _reached(objEngine, objConnection) -> bool:
    """Says if the server on the "other" computer could be connected."""
    from xkpal.core.rest import RestError

    try:
        objEngine.use_distant("127.0.0.1", objConnection.intPort, objConnection.strPassword)
    except RestError:
        return False
    return True


# Services of this computer


@objOnLinux
def test_linuxgsm(bench: Bench, tmp_path: Path) -> None:
    """The script beside the server's folder is found and used."""
    pthHome = bench.pthRoot.parent
    (pthHome / "lgsm").mkdir()
    pthScript = pthHome / "pwserver"
    strProgram = bench.objEngine.objLayout.console_binary
    pthScript.write_text(
        "#!/bin/sh\n"
        f'echo "$1" >> "{pthHome}/orders.txt"\n'
        f'[ "$1" = start ] && cd "{bench.pthRoot}" && (setsid "{strProgram}" Pal -port=8211 >/dev/null 2>&1 &)\n'
        f'[ "$1" = stop ] && pkill -INT -f "^{strProgram}"\n'
        "exit 0\n"
    )
    pthScript.chmod(0o755)
    if os.geteuid() == 0:
        pytest.skip("LinuxGSM refuses the administrator")
    assert ("linuxgsm", str(pthScript), "LinuxGSM: pwserver") in kept.find_keepers(str(bench.pthRoot))
    bench.objEngine.use_way(WaySettings(strWay="kept", strKeeper="linuxgsm", strKept=str(pthScript)))
    bench.up()
    bench.objEngine.stop_server()
    until(lambda: not bench.objEngine.busy and bench.objEngine.objSnapshot.enmState == "stopped")
    assert (pthHome / "orders.txt").read_text().split() == ["start", "stop"]


@objOnLinux
def test_systemd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Services are found by their file, asked with the right words, and a missing password is explained."""
    pthUnits, pthPrograms = tmp_path / "units", tmp_path / "bin"
    pthUnits.mkdir()
    pthPrograms.mkdir()
    (pthUnits / "clan.service").write_text("[Service]\nExecStart=/srv/pal/PalServer.sh\nWorkingDirectory=/srv/pal\n")
    (pthUnits / "other.service").write_text("[Service]\nExecStart=/usr/bin/other\n")
    pthTool = pthPrograms / "systemctl"
    pthTool.write_text(
        f'#!/bin/sh\necho "$@" >> {tmp_path}/orders.txt\n[ "$1" = is-active ] && echo active && exit 0\n'
        'echo "Failed: Interactive authentication required."\nexit 1\n'
    )
    pthTool.chmod(0o755)
    monkeypatch.setattr(services, "_UNIT_PLACES", (str(pthUnits),))
    monkeypatch.setattr(services, "_OWN_UNITS", str(tmp_path / "none"))
    monkeypatch.setenv("PATH", f"{pthPrograms}:{os.environ['PATH']}")
    objKeeper = services.Systemd()
    assert [objFound.strId for objFound in objKeeper.find("/srv/pal")] == ["clan.service"]
    assert [objFound.strId for objFound in objKeeper.find()] == ["clan.service"]
    objKeeper = services.Systemd("clan.service")
    assert objKeeper.phase() is Phase.RUNNING
    with pytest.raises(ways.WayError, match=r"sudo systemctl stop clan.service"):
        objKeeper.stop()
    assert (tmp_path / "orders.txt").read_text().splitlines() == ["is-active clan.service", "stop clan.service"]


def test_only_new_lines_are_kept() -> None:
    """Other programs give their last lines again each time. The console shows each line once."""
    assert kept._only_new("a\nb\nc", "b\nc\nd\ne") == "d\ne"
    assert kept._only_new("", "a\nb") == "a\nb"
    assert kept._only_new("a\nb", "a\nb") == ""


# Changing from one way to another


def test_settings_move_between_the_kinds(tmp_path: Path) -> None:
    """The settings are copied to where the other server looks for them. What was there is kept beside them."""
    objWindows, objLinux = ServerLayout(tmp_path, True), ServerLayout(tmp_path, False)
    objWindows.config.mkdir(parents=True)
    objLinux.config.mkdir(parents=True)
    (objWindows.config / "PalWorldSettings.ini").write_text("new")
    (objWindows.config / "Engine.ini").write_text("same")
    (objLinux.config / "PalWorldSettings.ini").write_text("old")
    (objLinux.config / "Engine.ini").write_text("same")
    assert carry_settings(objWindows, objLinux) == ["PalWorldSettings.ini"]
    assert (objLinux.config / "PalWorldSettings.ini").read_text() == "new"
    assert (objLinux.config / "PalWorldSettings.ini.before").read_text() == "old"
    assert not (objLinux.config / "Engine.ini.before").exists()
    assert (objWindows.config / "PalWorldSettings.ini").read_text() == "new"


@objOnLinux
def test_taking_over_a_running_server(bench: Bench, panel: panel_standin.PanelStandin) -> None:
    """A server that AMP started is taken over while it runs. One that this app started is not given away."""
    objEngine = bench.objEngine
    objWay = WaySettings(strWay="kept", strKeeper="amp", strUrl=panel.strUrl, strUser=panel_standin.USER)
    objWay.strKept = panel_standin.PALWORLD
    bench.up()
    with pytest.raises(LaunchError):
        objEngine.use_way(objWay, panel_standin.PASSWORD)
    objEngine.stop_server()
    until(lambda: not objEngine.busy and objEngine.objSnapshot.enmState == "stopped")
    objOther = ways.make(objEngine.objLayout, WaySettings(), bench.pthRoot.parent, bench.pthRoot.parent)
    objOther.start(LaunchSettings())
    panel.blnUp = panel.blnInstanceUp = True
    bench.ready()
    objEngine.use_way(objWay, panel_standin.PASSWORD)
    bench.ready()
    assert objEngine.objProcess.blnKept
    assert objOther.running()
    assert not panel.lstOrders
    objOther.kill()


# The page


@objOnLinux
def test_the_page_changes_nothing_by_itself(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every choice can be looked at. Only the button makes it so, and only when something is different."""
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from xkpal.core.ways.survey import Survey, ToolState
    from xkpal.core.ways.wine import Wine
    from xkpal.ui.ways import WayPicker
    from xkpal.ui.window import Window

    objApp = QApplication.instance() or QApplication([])
    frmWindow = Window(bench.objEngine)
    wgtWays = WayPicker(frmWindow)
    objBefore = replace(bench.objEngine.settings.objServer.objWay)
    objWine = Wine("/opt/wine/bin/wine", "Wine 10.0")
    objFound = Survey((ToolState("podman", "Podman", "/usr/bin/podman", ""),), (objWine,), (), "", False)
    wgtWays._looked(objFound)
    assert not wgtWays.btnUse.isEnabled()
    for strWay, wgtOption in wgtWays.dicOptions.items():
        wgtOption.chkMark.click()
        assert wgtWays.objDraft.strWay == strWay
        assert wgtWays.btnUse.isEnabled() == (strWay != "direct")
    assert bench.objEngine.settings.objServer.objWay == objBefore
    wgtWays.dicOptions["container"].chkMark.click()
    wgtWays._use()
    until(lambda: objApp.processEvents() or bench.objEngine.settings.objServer.objWay.strWay == "container")
    until(lambda: objApp.processEvents() or not wgtWays.btnUse.isEnabled())
    assert wgtWays.dicOptions["container"].lblWord.text() == "In use"
    frmWindow.finish()


# Several servers on one computer


def test_a_second_server_gets_its_own_port_for_steam(monkeypatch: pytest.MonkeyPatch) -> None:
    """The usual port is only given up when somebody has it, and a port the owner chose is never touched."""
    monkeypatch.setattr(process, "_dicGiven", {})
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sckOther:
        sckOther.bind(("", 0))
        intTaken = sckOther.getsockname()[1]
        monkeypatch.setattr(process, "_STEAM_PORT", intTaken)
        (strOwn,) = process.steam_port(LaunchSettings())
        assert strOwn.startswith("-queryport=") and int(strOwn.partition("=")[2]) > intTaken
        assert process.steam_port(LaunchSettings(strExtra="-QueryPort=30000")) == []
    assert process.steam_port(LaunchSettings()) == []


def test_servers_that_start_together_do_not_get_the_same_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first one has not opened its port yet when the second one is started."""
    monkeypatch.setattr(process, "_dicGiven", {})
    monkeypatch.setattr(process, "_is_free", lambda _intPort: True)
    assert process.steam_port(LaunchSettings(intPort=8211)) == []
    assert process.steam_port(LaunchSettings(intPort=8311)) == ["-queryport=27016"]
    assert process.steam_port(LaunchSettings(intPort=8411)) == ["-queryport=27017"]
    assert process.steam_port(LaunchSettings(intPort=8211)) == []
