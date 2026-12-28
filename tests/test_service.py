"""Running without a window: taking turns with a window, orders, the plan for the system, and passwords."""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from conftest import Bench, until
from xkpal.core import agreement
from xkpal.core.engine import Engine
from xkpal.core.files import read_json
from xkpal.core.paths import AppPaths
from xkpal.core.process import LaunchError
from xkpal.core.secrets import SecretStore
from xkpal.core.service import deputy, onlinux, onmac, onwindows, plan, runner, terminal
from xkpal.core.service.deputy import RESTING, WORKING, Deputy, Post, alive
from xkpal.core.service.plan import Plan
from xkpal.core.service.runner import AGAIN, Runner
from xkpal.core.service.turn import LOCK, Turn
from xkpal.core.settings import AppSettings


class Alone:
    """The app without a window, in a thread of this test."""

    def __init__(self, objPaths: AppPaths) -> None:
        """Starts it."""
        self.objRunner = Runner(objPaths, blnService=True)
        self.intCode = -1
        self._thrWork = threading.Thread(target=self._run, daemon=True)
        self._thrWork.start()

    def _run(self) -> None:
        """Works until the end and keeps the code."""
        self.intCode = self.objRunner.run()

    def end(self, blnShutdown: bool = False) -> None:
        """Ends it and waits for that."""
        self.objRunner.end(blnShutdown)
        self._thrWork.join(60)
        assert not self._thrWork.is_alive()

    @property
    def engine(self) -> Engine:
        """The engine, which is only there while no window is open."""
        objEngine = self.objRunner.objEngine
        assert objEngine is not None
        return objEngine


@pytest.fixture
def start_alone(bench: Bench) -> Iterator[Callable[[], Alone]]:
    """Starts the app without a window for the server of the bench, whose own engine is closed first."""
    lstMade: list[Alone] = []

    def begin() -> Alone:
        """Starts one."""
        bench.objEngine.close()
        lstMade.append(Alone(bench.objEngine.objPaths))
        return lstMade[-1]

    yield begin
    for objAlone in lstMade:
        objAlone.end()


def _state(bench: Bench) -> str:
    """What the service says that it does."""
    return alive(bench.objEngine.objPaths.pthRoot).strState


# Taking turns


def test_only_one_has_the_turn(tmp_path: Path) -> None:
    """The second one waits until the first gives it back, and can stop waiting."""
    objOne, objTwo = Turn(tmp_path), Turn(tmp_path)
    assert objOne.take() and objOne.mine and not objTwo.take()
    assert (tmp_path / LOCK).stat().st_size > 5
    lstAsked: list[int] = []
    assert not objTwo.take(20, lambda: bool(lstAsked.append(1)) or len(lstAsked) < 3)
    assert len(lstAsked) == 3
    objOne.give_back()
    assert objTwo.take(5) and not (objOne.mine or objOne.take())
    objTwo.give_back()
    assert not (tmp_path / LOCK).exists()


def test_a_program_that_was_ended_keeps_nothing(tmp_path: Path) -> None:
    """After a crash or a power cut the file is still there, and says nothing."""
    strCode = (
        "import sys,time; from pathlib import Path; from xkpal.core.service.turn import Turn;"
        f"objTurn = Turn(Path({str(tmp_path)!r})); print(objTurn.take(), flush=True); time.sleep(60)"
    )
    with subprocess.Popen([sys.executable, "-c", strCode], stdout=subprocess.PIPE, text=True) as prcOther:
        assert prcOther.stdout is not None and prcOther.stdout.readline().strip() == "True"
        objTurn = Turn(tmp_path)
        assert not objTurn.take()
        prcOther.kill()
    assert (tmp_path / LOCK).exists() and objTurn.take(5)
    objTurn.give_back()


# Orders


def test_orders_are_answered(tmp_path: Path) -> None:
    """An order comes back with its answer or its refusal. Nobody is asked when nobody rests."""
    objPost, objDeputy, evtOver = Post(tmp_path), Deputy(tmp_path), threading.Event()
    assert not objDeputy.ready
    objPost.say(WORKING)
    assert not objDeputy.ready
    objPost.say(RESTING)
    assert objDeputy.ready
    lstDone: list[str] = []

    def do(objOrder: deputy.Order) -> str:
        """Ends the server, and refuses everything else."""
        lstDone.append(objOrder.strWhat)
        if objOrder.strWhat != deputy.END:
            raise LaunchError("Not now.")
        return ""

    def answer() -> None:
        """Answers until the test is over."""
        while not evtOver.wait(0.02):
            objPost.answer(do)

    thrPost = threading.Thread(target=answer)
    thrPost.start()
    try:
        objDeputy.end()
        with pytest.raises(deputy.DeputyError, match="Not now"):
            objDeputy.close()
    finally:
        evtOver.set()
        thrPost.join()
    assert lstDone == [deputy.END, deputy.CLOSE]
    objPost.gone()
    assert not objDeputy.ready


def test_an_old_sign_of_life_counts_for_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A service that was ended cannot say goodbye."""
    Post(tmp_path).say(RESTING)
    assert Deputy(tmp_path).ready
    dblNow = time.time()
    monkeypatch.setattr(deputy.time, "time", lambda: dblNow + 60)
    assert not Deputy(tmp_path).ready


# The app without a window


def test_it_looks_after_the_server(bench: Bench, start_alone: Callable[[], Alone]) -> None:
    """It finds the server that runs, makes room for a window, does what that asks, and goes on afterwards."""
    bench.up()
    pthRoot = bench.objEngine.objPaths.pthRoot
    objAlone = start_alone()
    until(lambda: _state(bench) == WORKING and objAlone.engine.objSnapshot.enmLink == "ready")

    objTurn = Turn(pthRoot)
    assert not objTurn.take()
    objTurn.wish()
    assert objTurn.take(20)
    objTurn.end_wish()
    until(lambda: Deputy(pthRoot).ready)
    assert objAlone.objRunner.objEngine is None

    objWindow = Engine(bench.objEngine.objPaths, dblPoll=0.2)
    objWindow.use_deputy(Deputy(pthRoot))
    objWindow.start(blnFirst=False)
    try:
        until(lambda: objWindow.objSnapshot.enmLink == "ready")
        assert objWindow.objProcess is not None
        objWindow.stop_server()
        until(lambda: not objWindow.busy and not objWindow.objSnapshot.running)
        objWindow.start_server()
        until(lambda: objWindow.objSnapshot.enmLink == "ready" and not objWindow.busy)
        # The service started it, so this window has no child.
        assert not objWindow.objProcess.ours and objWindow.objProcess.pthLogFile is not None
        objWindow.stop_without_saving()
        until(lambda: not objWindow.busy and not objWindow.objSnapshot.running)
    finally:
        objWindow.close()
        objTurn.give_back()
    until(lambda: _state(bench) == WORKING and objAlone.objRunner.objEngine is not None)
    assert not objAlone.engine.objSnapshot.running


def test_a_window_that_gave_up_changes_nothing(bench: Bench, start_alone: Callable[[], Alone]) -> None:
    """A wish of long ago is ignored."""
    pthRoot = bench.objEngine.objPaths.pthRoot
    objTurn = Turn(pthRoot)
    objTurn.wish()
    dblOld = time.time() - 100
    os.utime(pthRoot / "window.wish", (dblOld, dblOld))
    start_alone()
    until(lambda: _state(bench) == WORKING)
    assert not objTurn.take(1)


def test_a_newer_version_is_used_soon(
    bench: Bench, start_alone: Callable[[], Alone], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A window can have updated the app. The service then ends with a code that lets the system start it again."""
    objTurn = Turn(bench.objEngine.objPaths.pthRoot)
    bench.objEngine.close()
    assert objTurn.take()
    objAlone = start_alone()
    until(lambda: _state(bench) == RESTING)
    monkeypatch.setattr(runner, "newer_ready", lambda: True)
    objTurn.give_back()
    until(lambda: objAlone.intCode == AGAIN)
    assert _state(bench) == ""


def test_the_running_version_is_not_newer() -> None:
    """Otherwise the service would start again after every window."""
    assert not runner.newer_ready()


def test_a_shutdown_saves_the_world(bench: Bench, start_alone: Callable[[], Alone]) -> None:
    """The server is stopped in the right way first. When the computer is back, so is the server."""
    bench.up()
    pthRan = bench.objEngine.objPaths.pthRoot / deputy.FOLDER / runner.RAN
    objAlone = start_alone()
    until(lambda: pthRan.is_file() and objAlone.engine.objSnapshot.enmLink == "ready")
    objAlone.end(blnShutdown=True)
    assert bench.objEngine.objProcess is not None and not bench.objEngine.objProcess.running()
    assert pthRan.is_file()

    os.utime(pthRan, (1_000_000_000, 1_000_000_000))
    objBack = start_alone()
    until(lambda: objBack.objRunner.objEngine is not None and objBack.engine.objSnapshot.enmLink == "ready")
    until(lambda: not objBack.engine.busy)


def test_a_shutdown_with_a_window_open(bench: Bench, start_alone: Callable[[], Alone]) -> None:
    """The window goes first and cannot wait for the server, so the service saves the world."""
    bench.up()
    objTurn = Turn(bench.objEngine.objPaths.pthRoot)
    bench.objEngine.close()
    assert objTurn.take()
    objAlone = start_alone()
    until(lambda: _state(bench) == RESTING)
    threading.Timer(1, objTurn.give_back).start()
    objAlone.end(blnShutdown=True)
    assert bench.objEngine.objProcess is not None and not bench.objEngine.objProcess.running()


def test_a_server_that_was_off_stays_off(bench: Bench, start_alone: Callable[[], Alone]) -> None:
    """Only a server that ran before the computer went off comes back."""
    objAlone = start_alone()
    until(lambda: _state(bench) == WORKING)
    time.sleep(1)
    assert not objAlone.engine.objSnapshot.running and not objAlone.engine.busy


def test_no_window_means_no_qt(tmp_path: Path) -> None:
    """A computer without a screen may not even be able to load the parts for windows."""
    agreement.accept(AppPaths(tmp_path))
    strCode = (
        "import sys, threading; sys.modules['PySide6'] = None;"
        "from xkpal.core.service import runner;"
        "fncReal = runner.Runner.run;"
        "runner.Runner.run = lambda objSelf: (threading.Timer(2, objSelf.end).start(), fncReal(objSelf))[1];"
        "from xkpal.__main__ import main; sys.argv[1:] = ['--no-window']; sys.exit(main())"
    )
    objDone = subprocess.run(
        [sys.executable, "-c", strCode],
        env={**os.environ, "XKPAL_DATA": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert objDone.returncode == 0, objDone.stderr
    assert "Ctrl+C" in objDone.stdout and "Traceback" not in objDone.stderr


# The plan for the system


def test_names(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Every server and every copy with its own folder gets another name, and all of them are plain."""
    monkeypatch.delenv("XKPAL_DATA", raising=False)
    assert plan.name_of(AppPaths(tmp_path)) == "xkiller-palworld"
    assert plan.name_of(AppPaths(tmp_path, "second")) == "xkiller-palworld-second"
    lstNames = [plan.name_of(AppPaths(tmp_path / strName, strName)) for strName in ("Zwei Köche", "zwei koche", "日本")]
    assert len(set(lstNames)) == 3 and all(strName.isascii() and " " not in strName for strName in lstNames)
    monkeypatch.setenv("XKPAL_DATA", str(tmp_path))
    assert plan.name_of(AppPaths(tmp_path)) != "xkiller-palworld"


def test_what_a_service_needs(tmp_path: Path) -> None:
    """Folders inside others are left out, and what is not used is not asked for."""
    objSettings = AppSettings()
    objSettings.objServer.strFolder = str(tmp_path / "server")
    objSettings.objBackup.strFolder = str(tmp_path / "server" / "backups")
    objSettings.objSite.strFolder = str(tmp_path / "shared")
    objSettings.dicFeatures["site"] = False
    objPlan = plan.make(AppPaths(tmp_path / "data"), objSettings)
    assert str(tmp_path / "server") in objPlan.lstWrite and str(tmp_path / "data") in objPlan.lstWrite
    assert not any("backups" in strFolder or "shared" in strFolder for strFolder in objPlan.lstWrite)
    assert objPlan.intPort == 0 and objPlan.blnStrict and "--service" in objPlan.lstCommand
    objSettings.dicFeatures["site"] = True
    objSettings.objServer.objWay.blnSandbox = True
    objPlan = plan.make(AppPaths(tmp_path / "data", "second"), objSettings)
    assert str(tmp_path / "shared") in objPlan.lstWrite and objPlan.intPort == objSettings.objSite.intPort
    assert not objPlan.blnStrict and objPlan.lstCommand[-2:] == ["--profile", "second"]


def test_the_file_for_systemd() -> None:
    """Strange letters in folder names must not change what it means."""
    strUnit = onlinux.unit(
        Plan("name", "100% mine", ["/opt/a b/$HOME/x%y", "--service"], {"XKPAL_DATA": '/home/"me"/$x\\'}, blnStrict=True)
    )
    assert "Description=100%% mine" in strUnit
    assert 'ExecStart="/opt/a b/$$HOME/x%%y" "--service"' in strUnit
    assert 'Environment="XKPAL_DATA=/home/\\"me\\"/$x\\\\"' in strUnit
    assert "ConditionPathExists=/opt/a b/$HOME/x%%y\n" in strUnit
    assert "KillMode=process" in strUnit and "NoNewPrivileges=yes" in strUnit


def test_the_file_for_a_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    """The job runs as the user and not as the owner of the computer."""
    monkeypatch.setattr(onmac.getpass, "getuser", lambda: "maverick")
    dicJob = plistlib.loads(onmac.job(Plan("name", "Title", ["/a b", "--service"], {"XKPAL_DATA": "/data"})))
    assert dicJob["UserName"] == "maverick" and dicJob["ProgramArguments"] == ["/a b", "--service"]
    assert dicJob["EnvironmentVariables"]["XKPAL_DATA"] == "/data" and dicJob["AbandonProcessGroup"]
    assert dicJob["KeepAlive"] == {"PathState": {"/a b": True}}


def test_the_account_of_a_windows_service() -> None:
    """Windows makes the number from the name. This one is the same on every Windows."""
    assert onwindows.sid_of("TrustedInstaller") == "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"


class PaperSystem:
    """Stands in for the services of the computer."""

    def __init__(self) -> None:
        """Starts without any service."""
        self.dicPlans: dict[str, Plan] = {}
        self.strRefusal = ""

    def problem(self) -> str:
        """This one can do everything."""
        return ""

    def there(self, strName: str) -> bool:
        """Says if the service is set up."""
        return strName in self.dicPlans

    def runs(self, strName: str) -> bool:
        """Every service runs as soon as it is there."""
        return self.there(strName)

    def turn_on(self, objPlan: Plan, _pthNotes: Path) -> None:
        """Remembers the plan, or refuses."""
        if self.strRefusal:
            raise plan.ServiceError(self.strRefusal)
        self.dicPlans[objPlan.strName] = objPlan

    def turn_off(self, objPlan: Plan, _pthNotes: Path) -> None:
        """Forgets the plan."""
        del self.dicPlans[objPlan.strName]


def test_on_and_off(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Passwords move along and come back. A change of folder is noticed, and a refusal leaves nothing behind."""
    objSystem, objEngine = PaperSystem(), bench.objEngine
    monkeypatch.setattr(plan, "system", lambda: objSystem)
    objEngine.objSecrets.set("telegram_token", "secret-1")

    objSystem.strRefusal = "Nothing was changed."
    with pytest.raises(plan.ServiceError):
        plan.turn_on(objEngine)
    assert not objEngine.objSecrets.for_service and not plan.status(objEngine.objPaths, objEngine.settings).blnSetUp

    objSystem.strRefusal = ""
    plan.turn_on(objEngine)
    assert objEngine.objSecrets.for_service and objEngine.objSecrets.get("telegram_token") == "secret-1"
    assert plan.status(objEngine.objPaths, objEngine.settings) == plan.Status(True, True)
    objEngine.settings.objBackup.strFolder = str(objEngine.objPaths.pthRoot.parent / "elsewhere")
    assert plan.status(objEngine.objPaths, objEngine.settings).blnOld
    plan.turn_on(objEngine)
    assert not plan.status(objEngine.objPaths, objEngine.settings).blnOld

    plan.turn_off(objEngine)
    assert not objSystem.dicPlans and not objEngine.objSecrets.for_service
    assert objEngine.objSecrets.get("telegram_token") == "secret-1"


def test_from_a_terminal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """On a computer without a screen, one command does it. An open window is not disturbed."""
    objSystem, objPaths, lstSaid = PaperSystem(), AppPaths(tmp_path), list[str]()
    monkeypatch.setattr(plan, "system", lambda: objSystem)
    assert terminal.from_terminal(objPaths, "show", lstSaid.append) == 0 and "Nothing looks after" in lstSaid[-1]
    assert terminal.from_terminal(objPaths, "on", lstSaid.append) == 0 and "from the moment" in lstSaid[-1]
    assert not (tmp_path / LOCK).exists() and not (tmp_path / "window.wish").exists()
    objTurn = Turn(tmp_path)
    assert objTurn.take()
    assert terminal.from_terminal(objPaths, "off", lstSaid.append) == 1 and "The app is open" in lstSaid[-1]
    objTurn.give_back()
    assert terminal.from_terminal(objPaths, "off", lstSaid.append) == 0 and not objSystem.dicPlans


def test_before_the_app_is_uninstalled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The services of all servers go, and nothing happens for those without one."""
    monkeypatch.setenv("XKPAL_DATA", str(tmp_path))
    objSystem, lstSaid = PaperSystem(), list[str]()
    monkeypatch.setattr(plan, "system", lambda: objSystem)
    for strProfile in ("", "Second", "Third"):
        objPaths = AppPaths.default(strProfile).ensure()
        assert strProfile == "Third" or terminal.from_terminal(objPaths, "on", lstSaid.append) == 0
    assert len(objSystem.dicPlans) == 2
    lstSaid.clear()
    assert terminal.forget(lstSaid.append) == 0 and not objSystem.dicPlans and len(lstSaid) == 2
    assert terminal.forget(lstSaid.append) == 0 and len(lstSaid) == 2


def test_an_administrator_looks_at_the_plan_first() -> None:
    """Only services of the app, and no folder of the computer itself."""
    plan.check(Plan(strName="xkiller-palworld-second-1a2b3c", lstWrite=[str(Path.home() / "server")]))
    for objPlan in (Plan(strName="WinDefend"), Plan(strName="xkiller-palworld", lstWrite=[Path.home().anchor])):
        with pytest.raises(plan.ServiceError):
            plan.check(objPlan)


def test_passwords_for_a_service(tmp_path: Path) -> None:
    """They can be read after both changes, also by a store that is opened later."""
    pthFile = tmp_path / "secrets.json"
    objStore = SecretStore(pthFile)
    objStore.set("one", "first")
    objStore.keep_for_service(True)
    objStore.set("two", "second")
    objLater = SecretStore(pthFile)
    assert objLater.for_service and (objLater.get("one"), objLater.get("two")) == ("first", "second")
    # Nothing of it is in the password store of the system, which a service cannot open.
    assert "@" not in read_json(pthFile).values()
    objLater.keep_for_service(False)
    assert not objLater.for_service and (objLater.get("one"), objLater.get("two")) == ("first", "second")
    assert not SecretStore(pthFile).for_service
