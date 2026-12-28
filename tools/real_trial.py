"""Tests an update on a copy of a real Palworld server: one that works, and one with a mod that is broken.

Run it with: python tools/real_trial.py <folder to work in>. It downloads about 6 GB and needs 8 more for the copy.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from realbench import RealBench

from xkpal.core import versions
from xkpal.core.layout import COPY_FOLDER


def look_in(objEngine) -> None:
    """Prints what the copy does while it is tried."""
    import re
    import time

    import psutil

    from xkpal.core.trial import double

    fncOld, fncStart = double.Double.answer, double.Double.start
    dicSeen: dict = {}

    def start(objSelf, objTask) -> None:
        dicSeen.clear()
        dicSeen["at"] = time.monotonic()
        dicSeen["steps"] = [15, 60, 110]
        fncStart(objSelf, objTask)

    def answer(objSelf):
        varSaid = fncOld(objSelf)
        dblAge = time.monotonic() - dicSeen["at"]
        if varSaid and not dicSeen.get("said"):
            dicSeen["said"] = True
            print("ANSWER after", round(dblAge), varSaid, flush=True)
        if dicSeen["steps"] and dblAge > dicSeen["steps"][0] and not varSaid:
            dicSeen["steps"].pop(0)
            print("AGE", round(dblAge), "ports", objSelf._intPort, objSelf._intRest, psutil.virtual_memory())
            for prcOne in psutil.process_iter(["pid", "name", "cmdline", "cpu_times", "memory_info"]):
                if "pal" in (prcOne.info["name"] or "").lower():
                    print(prcOne.info)
                    try:
                        print("   ", [(str(c.type)[-6:], c.laddr, c.status) for c in prcOne.net_connections()])
                    except Exception as exc:
                        print("   ", exc)
            try:
                print("SAYS", objSelf.client().info())
            except Exception as exc:
                print("SAYS", repr(exc))
            for pthIni in objSelf.objLayout.pthRoot.glob("Pal/Saved/Config/*/PalWorldSettings.ini"):
                strText = pthIni.read_text(errors="replace")
                print(pthIni, len(strText), re.findall(r"RESTAPI\w+=\w+|PublicPort=\d+|bUse\w+=\w+", strText))
            print("WORLDS", [str(one) for one in objSelf.objLayout.worlds.glob("*/*")][:10])
            for pthLog in [*(objEngine.objPaths.logs).rglob("*"), *objSelf.objLayout.pthRoot.glob("Pal/Saved/Logs/*")]:
                if pthLog.is_file() and "test-run" in str(pthLog):
                    print("LOG", pthLog, pthLog.stat().st_size, pthLog.read_text(errors="replace")[-3000:])
            sys.stdout.flush()
        return varSaid

    double.Double.answer, double.Double.start = answer, start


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

        from xkpal.core.trial import double, flight

        flight.PATIENCE = 120
        look_in(objEngine)
        tried("the installed version with its world", objEngine.try_update)
        if not objEngine.verdict.blnGood:
            fncSplit = double.split_arguments
            double.split_arguments = lambda strWords: [*fncSplit(strWords), "-xqueryport=27099"]
            double.Double.__init__.__globals__["_NOT_THESE"] = ("-port",)
            double.split_arguments = lambda strWords: [*fncSplit(strWords), "-queryport=27099"]
            tried("with a query port of its own", objEngine.try_update)
        if not objEngine.verdict.blnGood:
            objBench.stop()
            tried("while the real one is closed", objEngine.try_update)
        assert objEngine.verdict.blnGood and objEngine.objProcess.find().pid == intReal

        # The real one says that it is older, so Steam has to bring the newest one into the copy.
        versions.write_record(objLayout, "100", "100")
        pthMod = objLayout.paks / "Broken_P.pak"
        pthMod.write_bytes(b"This is not a mod." * 5000)
        objEngine.settings.objServerUpdate.blnTryFirst = True
        tried("an update with a broken mod", objEngine.install_server)
        print("The one to blame:", objEngine.verdict.strCulprit)
        assert not objEngine.verdict.blnGood and objEngine.verdict.strCulprit.startswith("Broken")
        assert objLayout.installed_build() == "100" and objEngine.objProcess.find().pid == intReal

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
