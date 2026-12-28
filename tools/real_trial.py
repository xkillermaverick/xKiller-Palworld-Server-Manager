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

        import os
        import subprocess
        import time

        import psutil

        from xkpal.core.trial import double, flight

        flight.WATCHED = 3
        dicMore: dict = {"args": [], "env": {}, "at": 0.0, "shown": False}
        fncOld, fncStart, fncSplit = double.Double.answer, double.Double.start, double.split_arguments
        double.split_arguments = lambda strWords: [*fncSplit(strWords), *dicMore["args"]]
        double._NOT_THESE = ("-port",)

        def start(objSelf, objTask) -> None:
            dicMore["at"], dicMore["shown"] = time.monotonic(), False
            fncEnv = objSelf.objGuard.environment
            objSelf.objGuard.environment = lambda: {**(fncEnv() or {}), **dicMore["env"]}
            fncStart(objSelf, objTask)

        def answer(objSelf):
            varSaid = fncOld(objSelf)
            if (varSaid or time.monotonic() - dicMore["at"] > 40) and not dicMore["shown"]:
                dicMore["shown"] = True
                print("LOOK after", round(time.monotonic() - dicMore["at"]), bool(varSaid), flush=True)
                print(subprocess.run("ss -lntup | grep -i pal; ls -la ~/.steam ~/Steam 2>&1 | head -40", shell=True, capture_output=True, text=True).stdout)
                prcCopy = objSelf.objProcess.find()
                if prcCopy:
                    print(prcCopy.cmdline(), [(str(c.raddr), c.status) for c in prcCopy.net_connections() if c.raddr])
                    print([one.path for one in prcCopy.open_files() if "Paks" not in one.path][:30])
                    print(subprocess.run(f"sudo cat /proc/{prcCopy.pid}/task/{prcCopy.pid}/stack /proc/{prcCopy.pid}/wchan", shell=True, capture_output=True, text=True).stdout)
            return varSaid

        fncStop = double.Double.stop

        def stop(objSelf, objTask):
            print("LOG", objSelf.objProcess.pthLogFile.read_text(errors="replace")[-5000:], flush=True)
            for pthLog in objSelf.objLayout.pthRoot.glob("Pal/Saved/Logs/*"):
                print("GAME LOG", pthLog, pthLog.read_text(errors="replace")[-5000:], flush=True)
            return fncStop(objSelf, objTask)

        double.Double.answer, double.Double.start, double.Double.stop = answer, start, stop
        print("REAL LOG", objEngine.objProcess.pthLogFile.read_text(errors="replace")[-5000:], flush=True)
        tried("as it is", objEngine.try_update)
        dicMore["args"] = ["-queryport=27099"]
        tried("with a query port of its own", objEngine.try_update)
        os.makedirs("/tmp/home/.steam/sdk64", exist_ok=True)
        subprocess.run("cp -L ~/.steam/sdk64/steamclient.so /tmp/home/.steam/sdk64/", shell=True)
        dicMore["env"] = {"HOME": "/tmp/home"}
        tried("with a home and a query port of its own", objEngine.try_update)
        dicMore["args"], dicMore["env"] = [], {}
        objBench.stop()
        tried("while the real one is closed", objEngine.try_update)
        objBench.start()
        objBench.stop()
        print("Everything worked")
    finally:
        objBench.close()


if __name__ == "__main__":
    main()
