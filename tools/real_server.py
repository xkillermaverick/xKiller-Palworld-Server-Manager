"""Takes a real Palworld server through a whole day: install, start, save, back up, restart and stop.

It also breaks the settings file to see it repaired, and measures the server at three speeds.
"""

import sys
import time
from pathlib import Path

from xkpal.core import ini
from xkpal.core.engine import Engine, Link, State
from xkpal.core.events import Event, Level
from xkpal.core.paths import AppPaths

pthFolder = Path(sys.argv[1]).resolve()
objEngine = Engine(AppPaths(pthFolder / "data"), dblPoll=1)
lstProblems: list[str] = []


def hear(varMessage: object) -> None:
    """Prints everything that happens and remembers what went wrong."""
    if isinstance(varMessage, Event):
        print(f"  {varMessage.strLevel}: {varMessage.strTitle}. {varMessage.strDetail}", flush=True)
        if varMessage.strLevel is Level.ERROR:
            lstProblems.append(varMessage.strTitle)


def until(strWhat: str, varCheck, dblMinutes: float) -> None:
    """Waits for something, shows the progress, and gives up when it takes too long."""
    print(f"Waiting for: {strWhat}", flush=True)
    dblEnd = time.monotonic() + dblMinutes * 60
    strShown = ""
    while not varCheck():
        objTask = objEngine.objSnapshot.objTask
        strWords = f"{objTask.strName}: {objTask.strDetail}" if objTask else ""
        if strWords != strShown:
            print(f"  {strWords}", flush=True)
            strShown = strWords
        if time.monotonic() > dblEnd or lstProblems:
            show_log()
            sys.exit(f"Failed while waiting for: {strWhat}. {lstProblems}")
        time.sleep(0.5)


def show_log() -> None:
    """Prints the end of the logs."""
    for pthFile in (pthFolder / "data").rglob("*.log"):
        print(f"--- {pthFile}")
        print(pthFile.read_text(encoding="utf-8", errors="replace")[-6000:], flush=True)


def stop() -> None:
    """Stops the server and waits until it is closed."""
    objEngine.stop_server()
    until("the server to close", lambda: not objEngine.busy and objEngine.objSnapshot.enmState is State.STOPPED, 5)


def ready() -> bool:
    """Says if the server answers and nothing is being done."""
    return objEngine.objSnapshot.enmLink is Link.READY and not objEngine.busy


objEngine.objBus.subscribe(hear)
objEngine.settings.dicFeatures = dict.fromkeys(objEngine.settings.dicFeatures, False)
objEngine.start()
try:
    objEngine.install_server(pthFolder / "server")
    until(
        "the download from Steam", lambda: objEngine.objLayout and objEngine.objLayout.installed and not objEngine.busy, 40
    )
    print("Build", objEngine.objLayout.installed_build())
    objEngine.start_server()
    until("the server to answer", ready, 10)
    objNow = objEngine.objSnapshot
    print("Answering:", objNow.objInfo, objNow.objMetrics, f"{objNow.intMemory / 1024**2:.0f} MB")
    objClient = objEngine.client()
    objClient.announce("Testing")
    objClient.save()
    print("Players:", objClient.players())
    objEngine.back_up()
    until("the backup", lambda: not objEngine.busy, 5)
    intFirst = objEngine.objProcess.find().pid
    objEngine.restart_server()
    until("the restart", lambda: ready() and objEngine.objProcess.find().pid != intFirst, 10)
    stop()

    # A line split in two and a wrong name are what people run into most. The server must end up using the values.
    dicValues = objEngine.objWorld.raw() | {"ServerName": '"Repaired by the app"', "ServerPlayerMaxNum": "7"}
    strBroken = ini.render(dicValues).replace(",ServerPlayerMaxNum", ",\nServerPlayerMaxNum")
    objEngine.objLayout.world_settings.write_text(strBroken, encoding="utf-8")
    print("Findings:", [objItem.strId for objItem in objEngine.check_settings()])
    dicSpeeds = {}
    for intRate in (0, 30, 120):
        objEngine.change_tuning({"intTickRate": intRate})
        objEngine.start_server()
        until(f"the server at {intRate or 60} ticks", ready, 10)
        assert objEngine.objSnapshot.objInfo.strName == "Repaired by the app", objEngine.objSnapshot.objInfo
        assert objEngine.objSnapshot.objMetrics.intMaxPlayers == 7, objEngine.objSnapshot.objMetrics
        time.sleep(90)
        lstReadings = []
        for _ in range(30):
            time.sleep(2)
            lstReadings.append((objEngine.objSnapshot.objMetrics.intFps, objEngine.objSnapshot.dblCpu))
        dicSpeeds[intRate or 60] = [
            round(sum(tupColumn) / len(lstReadings), 1) for tupColumn in zip(*lstReadings, strict=True)
        ]
        print(
            f"MEASURED {intRate or 60} ticks: server FPS {dicSpeeds[intRate or 60][0]}, processor {dicSpeeds[intRate or 60][1]}%"
        )
        stop()
        assert objEngine.objTuning.now().intTickRate == intRate, "The server changed Engine.ini as it closed"
    print("Engine.ini afterwards:", objEngine.objTuning.text()[-400:])
    lstLeft = [objItem.strId for objItem in objEngine.check_settings()]
    print("Findings afterwards:", lstLeft)
    assert not any(not objItem.blnAdvice for objItem in objEngine.check_settings())
    assert dicSpeeds[30][0] < 35 < 50 < dicSpeeds[60][0], dicSpeeds
    print("Everything worked.")
finally:
    prcFound = objEngine.objProcess.find() if objEngine.objProcess else None
    if prcFound:
        prcFound.kill()
    objEngine.close()
