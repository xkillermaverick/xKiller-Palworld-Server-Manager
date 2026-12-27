"""Takes a real Palworld server through a whole day: install, start, save, back up, restart and stop.

It also breaks the settings file to see it repaired, and measures the server at three speeds.
"""

import json
import sys
import time
from pathlib import Path

from xkpal.core import catalog, guard, guardlist, ini
from xkpal.core.addons import PALDEFENDER
from xkpal.core.engine import Engine, Link, State
from xkpal.core.events import Event, Level
from xkpal.core.paths import AppPaths
from xkpal.core.rcon import RconError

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


def try_guard() -> None:
    """Installs PalDefender, sets it before its first start, and changes it while the server runs."""
    objGuard = objEngine.objGuard
    objEngine.change_world_settings({"RCONEnabled": "True"})
    objEngine.install_addon(PALDEFENDER)
    until("PalDefender", lambda: objGuard.installed and not objEngine.busy, 5)
    objGuard.open_line()
    objEngine.change_guard_settings({"MOTD": '["Set before the first start"]', "chatMessageMaxLen": "99"})
    objEngine.start_server()
    until("the server with PalDefender", ready, 10)
    time.sleep(20)
    print("Files:", *sorted(str(pthFile.relative_to(objGuard.folder)) for pthFile in objGuard.folder.rglob("*")), sep="\n  ")
    dicFile = objGuard.file()
    print("Config.json:", json.dumps(dicFile, indent=1))
    print("RESTConfig.json:", objGuard.line_config.read_text(encoding="utf-8"))
    setFile = {strKey for strKey, _ in guard._flat(dicFile)}
    print("In the file and not in our list:", sorted(setFile - set(guardlist.BY_KEY) - guardlist.IDLE))
    print("In our list and not in the file:", sorted(set(guardlist.BY_KEY) - setFile))
    for strKey, varValue in guard._flat(dicFile):
        if strKey in guardlist.BY_KEY and not catalog.same(
            guardlist.BY_KEY[strKey], objGuard.raw()[strKey], guardlist.BY_KEY[strKey].strDefault
        ):
            print(f"  Another default: {strKey} = {varValue!r}")
    show_log()
    pthLog = objGuard.newest_log()
    print("Newest log:", pthLog, pthLog and pthLog.read_text(encoding="utf-8", errors="replace")[-3000:])
    for strCommand in ("version", "whitelist_add steam_76561198000000001", "whitelist_get", "reloadcfg"):
        try:
            print(f"Console {strCommand!r}:", objEngine.run_command(strCommand))
        except RconError as excError:
            print(f"Console {strCommand!r} did not work: {excError}")
    for strName in ("WhiteList.json", "Banlist.json", "Players.json"):
        pthFile = objGuard.folder / strName
        print(strName, pthFile.read_text(encoding="utf-8") if pthFile.is_file() else "is not there")
    print("PalDefender says it is version", objGuard.client().version())
    assert objEngine.change_guard_settings({"chatMessageMaxLen": "77"}), "The change waited, so the line did not work"
    time.sleep(3)
    assert objGuard.value("chatMessageMaxLen") == 77, objGuard.value("chatMessageMaxLen")
    stop()
    assert objGuard.value("chatMessageMaxLen") == 77, "PalDefender changed its file as the server closed"
    assert objGuard.value("MOTD") == ["Set before the first start"], objGuard.value("MOTD")
    objEngine.remove_addon(PALDEFENDER)
    until("PalDefender to be removed", lambda: not objEngine.busy, 2)
    assert not objGuard.installed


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
    try_guard()
    print("Everything worked.")
finally:
    prcFound = objEngine.objProcess.find() if objEngine.objProcess else None
    if prcFound:
        prcFound.kill()
    objEngine.close()
