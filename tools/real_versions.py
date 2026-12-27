"""Keeps the version of a real Palworld server, runs the server from that copy, goes forth again, and updates from it.

Run it with: python tools/real_versions.py <folder to work in>. It downloads about 6 GB and needs 12 more for the copies,
so it is run at GitHub. Steam gives nobody a really old server without an account, so the copy only says it is older.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from realbench import RealBench

from xkpal.core import text, versionlist, versions
from xkpal.core.layout import ServerLayout
from xkpal.core.steamcmd import SteamCmd, SteamError
from xkpal.core.tasks import Task


def show_left_out(objLayout: ServerLayout) -> None:
    """Prints what is not part of a version, so that a person can see if a file of the game is among it."""
    setGame = set(versions.game_files(objLayout))
    lstLeft = [
        pthFile.relative_to(objLayout.pthRoot)
        for pthFile in objLayout.pthRoot.rglob("*")
        if pthFile.is_file() and versions.FOLDER not in pthFile.parts and "Saved" not in pthFile.parts
    ]
    print(f"{len(setGame)} files belong to the game. Left out:")
    for pthFile in lstLeft:
        if pthFile not in setGame:
            print(f"  {pthFile}")


def make_older(objLayout: ServerLayout) -> None:
    """Lets the copy say that it is an older build."""
    pthNow = versions.folder(objLayout) / objLayout.installed_build()
    pthOlder = pthNow.rename(pthNow.with_name("100"))
    versions.write_record(ServerLayout(pthOlder, objLayout.blnWindows), "100", "100")


def refusal(objSteam: SteamCmd, objLayout: ServerLayout) -> None:
    """Asks for an older version with an account that never signed in here."""
    try:
        objSteam.fetch_older(
            "xkpal_nobody_1",
            versionlist.depot(objLayout.blnWindows),
            "123",
            Task("Fetch"),
            lambda strLine: print("  |", strLine),
        )
    except SteamError as excError:
        print(f"Steam's refusal in words: {excError}")
        assert "Sign in first" in str(excError)


def main() -> None:
    """The whole way."""
    pthWork = Path(sys.argv[1]).resolve()
    objBench = RealBench(pthWork)
    objEngine = objBench.objEngine
    try:
        objBench.install(pthWork / "server")
        objLayout = objEngine.objLayout
        assert objLayout is not None and objEngine.objWorld is not None
        objEngine.change_world_settings(objEngine.objWorld.connection_changes())
        objBench.start()
        objBench.until("the version to be written down", objEngine.objVersions.rows, 2)
        print(versions.identify(objLayout), objEngine.objVersions.rows())
        objBench.stop()
        strBuild = objLayout.installed_build()
        # What an owner has between the files of the game.
        lstOwn = [
            objLayout.binaries / "UE4SS-settings.ini",
            objLayout.paks / "LogicMods" / "Mine.pak",
            objLayout.paks / "Mine_P.pak",
        ]
        for pthOwn in lstOwn:
            pthOwn.parent.mkdir(exist_ok=True)
            pthOwn.write_text("mine")
        show_left_out(objLayout)

        print(f"Free: {text.size(shutil.disk_usage(objLayout.pthRoot).free)}")
        versions._SPARE = 1024**3
        versions.keep(objLayout, Task("Keep"))
        make_older(objLayout)
        for pthOwn in lstOwn[1:]:
            pthOwn.unlink()  # Not real packages, and the server would refuse them.
        objBench.start("the server to run again")
        objKept = versions.kept(objLayout, objEngine.objVersions)[0]
        print("Kept", objKept)
        objEngine.use_version(objKept)
        objBench.until(
            "the server to run from the copy", lambda: objBench.ready() and objLayout.installed_build() == "100", 10
        )
        assert objEngine.settings.objServerUpdate.blnStay and lstOwn[0].read_text() == "mine"
        assert [objOne.pthFolder.name for objOne in versions.kept(objLayout, objEngine.objVersions)] == [strBuild]

        print("Now Steam brings the newest one again, and the old one is kept")
        objEngine.settings.objServerUpdate.blnStay = False
        shutil.rmtree(versions.folder(objLayout) / strBuild)
        objEngine.install_server()
        objBench.until("the update", lambda: objBench.ready() and objLayout.installed_build() == strBuild, 40)
        assert [objOne.pthFolder.name for objOne in versions.kept(objLayout, objEngine.objVersions)] == ["100"]
        assert not versions.put_right(objLayout)
        objBench.stop()
        refusal(objEngine.steamcmd, objLayout)
        print("Everything worked")
    finally:
        objBench.close()


if __name__ == "__main__":
    main()
