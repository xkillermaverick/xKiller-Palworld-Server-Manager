"""Tests an update on a copy of a real Palworld server: one that works, and one with a mod that is broken.

Run it with: python tools/real_trial.py <folder to work in>. It downloads about 6 GB and needs 8 more for the copy.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from realbench import RealBench

from xkpal.core import versions
from xkpal.core.layout import COPY_FOLDER


def broken_mod() -> bytes:
    """A mod that was cut off while it was downloaded. Its last lines point to a list of files that is not there.

    The game skips a file that is no mod at all, but it cannot go on with one like this.
    """
    intMagic, intFormat, intListAt, intListSize = 0x5A6F12E1, 11, 1 << 40, 4096
    bytEnd = bytes(17) + struct.pack("<IIqq", intMagic, intFormat, intListAt, intListSize) + bytes(20) + bytes(5 * 32)
    return bytes(90_000) + bytEnd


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
        intReal, strBuild = objEngine.objProcess.find().pid, objLayout.installed_build()

        def tried(strWhat: str, fncStart) -> None:
            """Starts a job and waits for its end."""
            print(f"== {strWhat}")
            objTask = fncStart()
            objBench.until(strWhat, lambda: objTask.objFinished.is_set() and not objEngine.busy, 45)
            print("Problem:", objTask.strProblem or "none", "Verdict:", objEngine.verdict)
            assert not (objLayout.pthRoot / COPY_FOLDER).exists(), "The copy was left behind"

        tried("the installed version with its world", objEngine.try_update)
        assert objEngine.verdict.blnGood and objEngine.objProcess.find().pid == intReal

        # The real one says that it is older, so Steam has to bring the newest one into the copy.
        versions.write_record(objLayout, "100", "100")
        pthMod = objLayout.paks / "Broken_P.pak"
        pthMod.write_bytes(broken_mod())
        objEngine.settings.objServerUpdate.blnTryFirst = True
        tried("an update with a broken mod", objEngine.install_server)
        print("The one to blame:", objEngine.verdict.strCulprit)
        assert not objEngine.verdict.blnGood and objEngine.verdict.strCulprit.startswith("Broken")
        assert objLayout.installed_build() == "100" and objEngine.objProcess.find().pid == intReal

        # That it said no is what was wanted, so it does not count as a problem.
        objBench.lstProblems.clear()
        pthMod.unlink()
        tried("the update without it", objEngine.install_server)
        objBench.until("the updated server", objBench.ready, 10)
        assert objEngine.verdict.blnGood and objLayout.installed_build() == strBuild
        assert objEngine.objProcess.find().pid != intReal
        objBench.stop()
        print("Everything worked")
    finally:
        objBench.close()


if __name__ == "__main__":
    main()
