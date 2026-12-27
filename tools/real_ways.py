"""Runs a real Palworld server in every way this computer offers: container, Wine and sandbox.

The first word says where, the others say which ways to try, for example ``container sandbox wine wine-sandbox``.
"""

import os
import sys
import time
from pathlib import Path

from realbench import RealBench

from xkpal.core import ways
from xkpal.core.settings import WaySettings
from xkpal.core.ways.survey import look_around

WAYS = {
    "container": WaySettings(strWay="container"),
    "sandbox": WaySettings(blnSandbox=True),
    "wine": WaySettings(strWay="wine"),
    "wine-sandbox": WaySettings(strWay="wine", blnSandbox=True),
}
objBench = RealBench(Path(sys.argv[1]))
objEngine = objBench.objEngine


def try_way(strWay: str) -> None:
    """Installs the server if it is not there yet, starts it, saves, finds it again, restarts it and stops it."""
    objWay = WAYS[strWay]
    pthServer = objBench.pthFolder / "server"
    print(f"=== {strWay} ===", flush=True)
    objEngine.use_way(objWay)
    if not ways.layout(pthServer, objWay).installed:
        objBench.install(pthServer)
    objProcess = objEngine.objProcess
    assert objProcess is not None
    print("Problem:", objProcess.problem() or "none", flush=True)
    objBench.start(f"the server, {strWay}")
    prcServer = objProcess.find()
    assert prcServer is not None, "The server runs, but its process was not found"
    objNow = objEngine.objSnapshot
    print("Answering:", objNow.objInfo, f"{objNow.intMemory / 1024**2:.0f} MB, process {prcServer.pid}", flush=True)
    objClient = objEngine.client()
    objClient.announce("Testing")
    objClient.save()
    objAgain = ways.make(objEngine.objLayout, objWay, objEngine.objPaths.pthRoot, objEngine.objPaths.logs)
    assert objAgain.find() == prcServer, "A new app did not find the running server"
    objEngine.restart_server()
    objBench.until("the restart", lambda: objBench.ready() and objProcess.find() != prcServer, 10)
    lstWorlds = list((pthServer / "Pal" / "Saved" / "SaveGames").rglob("Level.sav"))
    assert lstWorlds, "No world was saved"
    objBench.stop()
    print(f"Worlds: {len(lstWorlds)}. Written by the user: {all(os.access(pthWorld, os.W_OK) for pthWorld in lstWorlds)}")
    time.sleep(3)


try:
    print("This computer has:", look_around(str(objBench.pthFolder / "server")), flush=True)
    for strName in sys.argv[2:]:
        try_way(strName)
    print("Everything worked.")
except Exception:
    objBench.show_log()
    raise
finally:
    objBench.close()
