"""Sets the service up on this computer, lets it look after a real Palworld server, and removes it again.

Start it with an empty folder. On Windows it needs an administrator, and on Linux a user whose programs may stay.
"""

import os
import subprocess
import sys
from pathlib import Path

pthFolder = Path(sys.argv[1]).resolve()
# The service finds its settings here, so this has to be known before anything of the app is loaded.
os.environ["XKPAL_DATA"] = str(pthFolder / "data")

import psutil  # noqa: E402
from realbench import RealBench  # noqa: E402

from xkpal.core.engine import Engine  # noqa: E402
from xkpal.core.layout import WINDOWS  # noqa: E402
from xkpal.core.paths import AppPaths  # noqa: E402
from xkpal.core.service import plan  # noqa: E402
from xkpal.core.service.deputy import RESTING, WORKING, Deputy, alive  # noqa: E402
from xkpal.core.service.turn import Turn  # noqa: E402

objBench = RealBench(pthFolder)
objPaths = objBench.objEngine.objPaths
assert objPaths == AppPaths.default(""), (objPaths, AppPaths.default(""))
objTurn = Turn(objPaths.pthRoot)


def server() -> psutil.Process:
    """The program of the server."""
    prcServer = objBench.objEngine.objProcess.find()
    assert prcServer is not None, "The server does not run"
    return prcServer


def is_service(strState: str) -> bool:
    """Says if the service is there and does this now."""
    objAlive = alive(objPaths.pthRoot)
    return objAlive.fresh and objAlive.strState == strState


def order_service(strWhat: str) -> None:
    """Stops or starts the service the way the system does it."""
    strName = plan.name_of(objPaths)
    lstCommand = ["sc.exe", strWhat, strName] if WINDOWS else ["systemctl", "--user", strWhat, f"{strName}.service"]
    varDone = subprocess.run(lstCommand, capture_output=True, text=True, check=False)
    print(f"{strWhat}:", varDone.returncode, varDone.stdout.strip()[-300:], varDone.stderr.strip()[-300:], flush=True)


def let_go() -> None:
    """Closes the window: the service goes on."""
    objBench.objEngine.close()
    objTurn.give_back()
    objBench.until("the service to go on", lambda: is_service(WORKING), 1)


def take_over() -> None:
    """Opens the window again: the service makes room."""
    objTurn.wish()
    objBench.until("the service to make room", lambda: objTurn.take(1, lambda: objTurn.wish() or True), 1)
    objTurn.end_wish()
    objBench.objEngine = Engine(objPaths, dblPoll=1)
    objBench.objEngine.use_deputy(Deputy(objPaths.pthRoot))
    objBench.objEngine.objBus.subscribe(objBench._hear)
    objBench.objEngine.start(blnFirst=False)
    objBench.until("the service to rest", lambda: is_service(RESTING), 1)


def in_terminal(strWhat: str) -> str:
    """What the app says in a terminal."""
    varDone = subprocess.run(
        [sys.executable, "-m", "xkpal", "--at-boot", strWhat], capture_output=True, text=True, check=False
    )
    print(f"--at-boot {strWhat}:", varDone.returncode, varDone.stdout, varDone.stderr[-2000:], flush=True)
    assert varDone.returncode == 0
    return varDone.stdout


try:
    assert objTurn.take(), "Something else looks after this folder"
    objBench.objEngine.use_deputy(Deputy(objPaths.pthRoot))
    objBench.install(pthFolder / "server")
    objBench.start()
    objBench.stop()

    plan.turn_on(objBench.objEngine)
    objBench.until("the service to rest", lambda: is_service(RESTING), 1)
    print("Status:", plan.status(objPaths, objBench.objEngine.settings))
    objBench.start("the server, started by the service")
    prcFirst = server()
    print("The server belongs to:", prcFirst.username(), "and this test to:", psutil.Process().username(), flush=True)
    if WINDOWS:
        assert "xkiller-palworld" in prcFirst.username().lower(), "The server has the rights of this user"
    else:
        strGroup = Path(f"/proc/{prcFirst.pid}/cgroup").read_text()
        assert "xkiller-palworld" in strGroup, f"The server would end with this user: {strGroup}"

    let_go()
    assert server().pid == prcFirst.pid, "The server was started again when the window closed"
    order_service("stop")
    objBench.until("the service to end", lambda: not is_service(WORKING), 2)
    assert server().pid == prcFirst.pid, "The server ended together with the service"
    order_service("start")
    objBench.until("the service to come back", lambda: is_service(WORKING), 2)
    assert server().pid == prcFirst.pid, "The server was started again when the service came back"

    take_over()
    objBench.until("the server to answer", objBench.ready, 2)
    objBench.objEngine.restart_server()
    objBench.until("the restart", lambda: objBench.ready() and server().pid != prcFirst.pid, 10)
    print("After a restart it belongs to:", server().username(), flush=True)
    objBench.objEngine.stop_without_saving()
    objBench.until("the server to be ended", lambda: not objBench.objEngine.objProcess.running(), 2)
    objBench.until("the app to be done", lambda: not objBench.objEngine.busy, 2)

    if WINDOWS:
        objBench.objEngine.settings.objServer.objWay.blnSandbox = True
        objBench.objEngine.save_settings()
        objBench.start("the server in the sandbox, started by the service")
        print("In the sandbox it belongs to:", server().username(), flush=True)
        objBench.stop()
        objBench.objEngine.settings.objServer.objWay.blnSandbox = False
        objBench.objEngine.save_settings()

    let_go()
    assert "looks after the server" in in_terminal("show")
    assert "Nothing looks after the server" in in_terminal("off")
    assert "looks after the server" in in_terminal("on")
    objBench.until("the service to work", lambda: is_service(WORKING), 2)
    take_over()
    plan.turn_off(objBench.objEngine)
    objStatus = plan.status(objPaths, objBench.objEngine.settings)
    assert not objStatus.blnSetUp and not is_service(RESTING), objStatus
    if WINDOWS:
        varRules = subprocess.run(["icacls", str(pthFolder / "server")], capture_output=True, text=True, check=False)
        print(varRules.stdout, flush=True)
        assert "S-1-5-80" not in varRules.stdout and "NT SERVICE\\xkiller" not in varRules.stdout
    objBench.start("the server, started by the app itself again")
    print("Now it belongs to:", server().username(), flush=True)
    objBench.stop()
    print("Everything worked.")
except BaseException:
    objBench.show_log()
    raise
finally:
    objBench.close()
    objTurn.give_back()
