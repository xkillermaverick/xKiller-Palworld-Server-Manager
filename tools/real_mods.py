"""Puts mods in a real Palworld server on Windows and reads in the loaders' own log whether they ran.

It installs UE4SS and PalSchema, adds a script mod and a PalSchema mod made here and a few real ones from
Thunderstore, turns one off, and takes everything out again. The server has to start every time, only a mod from
the website may break it. Those are added one by one, so it shows which one does, and what the computer says about it.
"""

import ctypes
import sys
import time
import zipfile
from pathlib import Path

from realbench import RealBench

from xkpal.core.addons import LOADERS, latest
from xkpal.core.detective import Case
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


def show_windows() -> None:
    """Prints the windows that are open, because a message nobody can click away stops a server."""
    objUser = ctypes.windll.user32
    typVisit = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def words(ptrWindow: int) -> str:
        """The text of a window."""
        strText = ctypes.create_unicode_buffer(2000)
        objUser.GetWindowTextW(ctypes.c_void_p(ptrWindow), strText, 2000)
        return strText.value

    def visit(ptrWindow: int, _ptrMore: int) -> bool:
        """Prints one window with what is inside it."""
        if objUser.IsWindowVisible(ctypes.c_void_p(ptrWindow)) and words(ptrWindow):
            print("  Window:", words(ptrWindow))
            objUser.EnumChildWindows(ctypes.c_void_p(ptrWindow), typInside, None)
        return True

    def inside(ptrPart: int, _ptrMore: int) -> bool:
        """Prints a part of a window."""
        if words(ptrPart):
            print("    ", words(ptrPart)[:300])
        return True

    typInside = typVisit(inside)
    objUser.EnumWindows(typVisit(visit), None)


def explained() -> Case | None:
    """What the crash detective says about this start."""
    objDetective = objEngine.objFeatures.get("crash_detective")
    dblStarted = objEngine.objSnapshot.dblStartedAt or 0.0
    return next((objCase for objCase in objDetective.cases() if objCase.dblAt >= dblStarted), None)


def runs_with(strMod: str) -> bool:
    """Starts the server and says if it answers with this mod in it. If not, the crash detective has to name the mod."""
    dblAsked = time.monotonic()
    objEngine.start_server()
    while not objBench.ready() and time.monotonic() - dblAsked < 240 and not objBench.lstProblems:
        if objEngine.objSnapshot.dblStartedAt and explained() is not None:
            break
        time.sleep(1)
    blnRuns = objBench.ready()
    print(f"With {strMod}: {'it runs' if blnRuns else 'it does NOT run'} after {time.monotonic() - dblAsked:.0f} s")
    if blnRuns:
        time.sleep(15)
        print("--- UE4SS.log\n", log_text()[-3000:])
        objBench.stop()
        return True
    objCase = explained()
    if objCase is None:
        show_windows()
        print("--- UE4SS.log\n", log_text()[-6000:])
        objBench.show_log()
        sys.exit(f"The server does not run with {strMod}, and the crash detective does not say why")
    print(f"  The crash detective says: {objCase.strTitle}. {objCase.strWhy}", *objCase.lstSteps, sep="\n    ")
    assert any(strMod in strStep for strStep, _ in objCase.lstSteps), f"It does not name {strMod}"
    objEngine.cancel()
    objBench.until("the start to be given up", lambda: not objEngine.busy, 5)
    objTask = objEngine.stop_without_saving()
    objBench.until("the server to be ended", lambda: objTask.objFinished.is_set() and not objEngine.objProcess.running(), 3)
    objBench.lstProblems.clear()
    return False


def add_from_website() -> list[Found]:
    """Adds the most used mods from Thunderstore that say they work on a server, and keeps the ones that do."""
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
            if objTask.strProblem:
                continue
            show_mods(f"with {objFound.strName}")
            if runs_with(objFound.strName):
                lstAdded.append(objFound)
                continue
            for objShown in objEngine.shown_mods():
                if objShown.objKept is not None and objShown.strName == objFound.strName:
                    print("  Removed", objEngine.remove_mod(objShown.tupMods[0]))
    return lstAdded


try:
    objBench.install(objBench.pthFolder / "server")
    objEngine.settings.dicFeatures["crash_detective"] = True
    objEngine.save_settings()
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
