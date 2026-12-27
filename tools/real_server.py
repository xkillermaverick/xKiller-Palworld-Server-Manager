"""Takes a real Palworld server through a whole day: install, start, save, back up, restart and stop.

It also breaks the settings file to see it repaired, and measures the server at three speeds.
"""

import json
import sys
import time
from pathlib import Path

from realbench import RealBench

from xkpal.core import catalog, guard, guardlist, ini
from xkpal.core.addons import PALDEFENDER
from xkpal.core.rcon import RconError

objBench = RealBench(Path(sys.argv[1]))
objEngine = objBench.objEngine


def try_guard() -> None:
    """Installs PalDefender, sets it before its first start, and changes it while the server runs."""
    objGuard = objEngine.objGuard
    objEngine.change_world_settings({"RCONEnabled": "True"})
    objEngine.install_addon(PALDEFENDER)
    objBench.until("PalDefender", lambda: objGuard.installed and not objEngine.busy, 5)
    objGuard.open_line()
    objEngine.change_guard_settings({"MOTD": '["Set before the first start"]', "chatMessageMaxLen": "99"})
    objBench.start("the server with PalDefender")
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
    objBench.show_log()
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
    objBench.stop()
    assert objGuard.value("chatMessageMaxLen") == 77, "PalDefender changed its file as the server closed"
    assert objGuard.value("MOTD") == ["Set before the first start"], objGuard.value("MOTD")
    objEngine.remove_addon(PALDEFENDER)
    objBench.until("PalDefender to be removed", lambda: not objEngine.busy, 2)
    assert not objGuard.installed


def try_bans() -> None:
    """Bans two players who are not there, and shows what the server writes down about it."""
    pthList = objEngine.objLayout.ban_list
    tupIds = ("steam_76561198000000001", "gdk_2535400000000001")

    def show(strWhen: str) -> str:
        """The list as the server wrote it."""
        time.sleep(3)
        strText = pthList.read_text(encoding="utf-8", errors="replace") if pthList.is_file() else "(no file)"
        print(f"Ban list {strWhen}: {strText!r}, the app reads {objEngine.banned()}")
        return strText

    show("at first")
    for strId in tupIds:
        objEngine.ban_id(strId, "Testing")
    show("after two bans")
    assert set(tupIds) <= set(objEngine.banned()), objEngine.banned()
    objEngine.unban(tupIds[0])
    show("after one was let in again")
    assert tupIds[0] not in objEngine.banned(), objEngine.banned()
    objBench.stop()
    show("after the server closed")
    # The app may one day write this list itself while the server is closed. Does the server take that over?
    pthList.write_text(f"{tupIds[0]}\n", encoding="utf-8")
    objBench.start("the server with a changed ban list")
    show("after a start with a changed list")
    objEngine.unban(tupIds[0])
    show("after that one was let in again")


try:
    objBench.install(objBench.pthFolder / "server")
    objBench.start()
    objNow = objEngine.objSnapshot
    print("Answering:", objNow.objInfo, objNow.objMetrics, f"{objNow.intMemory / 1024**2:.0f} MB")
    objClient = objEngine.client()
    objClient.announce("Testing")
    objClient.save()
    print("Players:", objClient.players())
    objEngine.back_up()
    objBench.until("the backup", lambda: not objEngine.busy, 5)
    intFirst = objEngine.objProcess.find().pid
    objEngine.restart_server()
    objBench.until("the restart", lambda: objBench.ready() and objEngine.objProcess.find().pid != intFirst, 10)
    try_bans()
    if "--bans" in sys.argv:
        print("Only the bans were asked for.")
        sys.exit(0)
    objBench.stop()

    # A line split in two and a wrong name are what people run into most. The server must end up using the values.
    dicValues = objEngine.objWorld.raw() | {"ServerName": '"Repaired by the app"', "ServerPlayerMaxNum": "7"}
    strBroken = ini.render(dicValues).replace(",ServerPlayerMaxNum", ",\nServerPlayerMaxNum")
    objEngine.objLayout.world_settings.write_text(strBroken, encoding="utf-8")
    print("Findings:", [objItem.strId for objItem in objEngine.check_settings()])
    dicSpeeds = {}
    for intRate in (0, 30, 120):
        objEngine.change_tuning({"intTickRate": intRate})
        objBench.start(f"the server at {intRate or 60} ticks")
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
        objBench.stop()
        assert objEngine.objTuning.now().intTickRate == intRate, "The server changed Engine.ini as it closed"
    print("Engine.ini afterwards:", objEngine.objTuning.text()[-400:])
    lstLeft = [objItem.strId for objItem in objEngine.check_settings()]
    print("Findings afterwards:", lstLeft)
    assert not any(not objItem.blnAdvice for objItem in objEngine.check_settings())
    assert dicSpeeds[30][0] < 35 < 50 < dicSpeeds[60][0], dicSpeeds
    try_guard()
    print("Everything worked.")
finally:
    objBench.close()
