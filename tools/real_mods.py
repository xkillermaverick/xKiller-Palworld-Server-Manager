"""Puts mods in a real Palworld server on Windows and reads in the loaders' own log whether they ran.

It installs UE4SS and PalSchema, adds a script mod and a PalSchema mod made here and a few real ones from
Thunderstore, turns one off, and takes everything out again. The server has to start every time.
"""

import sys
import time
import zipfile
from pathlib import Path

from realbench import RealBench

from xkpal.core.addons import LOADERS, latest
from xkpal.core.modstore.goods import Found, Wish
from xkpal.core.modstore.judge import Fit
from xkpal.core.parts.modstore import ModStore

SAID = "xkpal: this script mod runs"

objBench = RealBench(Path(sys.argv[1]))
objEngine = objBench.objEngine


def packed(strName: str, dicFiles: dict[str, str]) -> Path:
    """Makes a mod to add."""
    pthFile = objBench.pthFolder / f"{strName}.zip"
    with zipfile.ZipFile(pthFile, "w") as filZip:
        for strInside, strText in dicFiles.items():
            filZip.writestr(strInside, strText)
    return pthFile


def log_text() -> str:
    """The log of UE4SS, which it starts anew each time."""
    lstLogs = list(objEngine.objLayout.binaries.rglob("UE4SS.log"))
    print("Logs:", *lstLogs)
    return "\n".join(pthLog.read_text(encoding="utf-8", errors="replace") for pthLog in lstLogs)


def show_mods(strWhen: str) -> None:
    """Prints the mods the way the app sees them."""
    print(f"Mods {strWhen}:")
    for objShown in objEngine.shown_mods():
        print(" ", objShown.strName, [(objMod.strName, objMod.strKind, objMod.blnEnabled) for objMod in objShown.tupMods])


def add_from_website() -> list[Found]:
    """Adds the most used mods from Thunderstore that say they work on a server."""
    objEngine.settings.objModStore.blnThunder = True
    objStore = ModStore(objEngine)
    _, lstFound = objStore.find("thunderstore", Wish("", strSort="downloads"))
    lstAdded: list[Found] = []
    for objFound in lstFound:
        objDetails = objStore.details(objFound)
        enmFit = objDetails.objFound.enmFit
        print("Found", objFound.strName, objFound.strVersion, enmFit)
        if (
            len(lstAdded) < 3
            and enmFit in (Fit.SERVER, Fit.UNKNOWN)
            and objDetails.lstFiles
            and objDetails.lstFiles[0].strAddress
        ):
            objTask = objStore.fetch(objFound, objDetails.lstFiles[0])
            objBench.until(objFound.strName, objTask.objFinished.is_set, 5)
            print("  Added" if not objTask.strProblem else f"  Not added: {objTask.strProblem}")
            if not objTask.strProblem:
                lstAdded.append(objFound)
    return lstAdded


try:
    objBench.install(objBench.pthFolder / "server")
    print("Loaders:", [(objAddon.strName, latest(objAddon, True).strVersion) for objAddon in LOADERS])
    objEngine.install_addon(*LOADERS)
    objBench.until("the loaders", lambda: not objEngine.busy, 5)
    print(objEngine.add_mod(packed("XkpalHello", {"XkpalHello/Scripts/main.lua": f'print("{SAID}\\n")\n'})))
    dicWood = '{"DT_ItemDataTable": {"Wood": {"MaxStackCount": 12345}}}'
    print(objEngine.add_mod(packed("XkpalWood", {"XkpalWood/raw/wood.json": dicWood})))
    show_mods("before the first start")
    objBench.start("the server with a script mod and a PalSchema mod")
    time.sleep(20)
    strLog = log_text()
    print("--- UE4SS.log\n", strLog[-9000:])
    assert SAID in strLog, "The script mod did not run"
    assert "PalSchema" in strLog, "PalSchema did not start"
    objBench.stop()

    assert add_from_website(), "No mod from the website could be added"
    objHello = next(objShown for objShown in objEngine.shown_mods() if objShown.strName == "XkpalHello")
    objEngine.switch_mod(objHello, False)
    show_mods("with mods from the website, and one turned off")
    objBench.start("the server with mods from the website")
    time.sleep(20)
    strLog = log_text()
    print("--- UE4SS.log\n", strLog[-9000:])
    assert SAID not in strLog, "The script mod ran although it was turned off"
    assert strLog, "UE4SS did not start"
    objBench.stop()

    for objShown in objEngine.shown_mods():
        if objShown.tupMods[0].can_switch:
            print("Removed", objEngine.remove_mod(objShown.tupMods[0]))
    show_mods("after removing")
    for objAddon in reversed(LOADERS):
        objTask = objEngine.remove_addon(objAddon)
        objBench.until(f"{objAddon.strName} to be removed", objTask.objFinished.is_set, 2)
        assert not objTask.strProblem, objTask.strProblem
    print("Left beside the server:", sorted(pthOne.name for pthOne in objEngine.objLayout.binaries.iterdir()))
    objBench.start("the server without mods")
    objBench.stop()
    print("Everything worked.")
finally:
    objBench.close()
