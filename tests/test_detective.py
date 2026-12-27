"""The crash detective: reading reports, asking the computer, weighing it, and showing it."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import psutil
import pytest

from conftest import Bench, spin, until, words
from xkpal.core import report
from xkpal.core.detective import Case, Casebook, Facts, Note, gameside, systemside, windowside
from xkpal.core.detective.setup import Setup, changes, look
from xkpal.core.detective.verdict import judge
from xkpal.core.events import Kind
from xkpal.core.layout import WINDOWS, ServerLayout
from xkpal.core.mods import OWN, Mod
from xkpal.core.modstore.shown import Shown
from xkpal.core.parts import detective as part

GB = 1024**3
STACK = """Fatal error: [File:Unknown] [Line: 1240]
Failed Save

0x00007ff61b2c4d10 PalServer-Win64-Shipping-Cmd.exe!UnknownFunction []
"""
CALLS = """PalServer-Win64-Shipping-Cmd 0x00007ff6156d0000 + 2f7b0c1
MapUnlocker                          0x00007ff8166d0000 + 1c2d
KERNEL32                             0x00007ff8a56d0000 + 17374"""


def context(strMessage: str = "", strCalls: str = "", strMore: str = "") -> str:
    """A report as Unreal Engine writes it, with only the fields that matter."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<FGenericCrashContext>\n<RuntimeProperties>\n'
        f"<ErrorMessage>{strMessage}</ErrorMessage>\n<CallStack></CallStack>\n<PCallStack>\n{strCalls}\n</PCallStack>\n"
        f"<SecondsSinceStart>420</SecondsSinceStart>\n{strMore}</RuntimeProperties>\n</FGenericCrashContext>\n"
    )


def leave(pthRoot: Path, strText: str, strName: str = "UECC-Windows-1") -> Path:
    """Puts a report where Palworld does."""
    pthReport = pthRoot / "Pal" / "Saved" / "Crashes" / strName / gameside.REPORT
    pthReport.parent.mkdir(parents=True)
    pthReport.write_text(strText, encoding="utf-8")
    return pthReport


def event(strWho: str, intNumber: int, *strValues: str) -> str:
    """One entry of the Windows event log, as ``wevtutil`` prints it."""
    strData = "".join(f"<Data>{strValue}</Data>" for strValue in strValues)
    return (
        "<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>"
        f"<Provider Name='{strWho}' Guid='{{0}}'/><EventID Qualifiers='0'>{intNumber}</EventID></System>"
        f"<EventData>{strData}</EventData></Event>\r\n"
    )


def facts(**dicWith: object) -> Facts:
    """Facts about a crash after an hour."""
    dblNow = time.time()
    return Facts(**({"dblAt": dblNow, "dblStarted": dblNow - 3600} | dicWith))


# Reading


def test_a_report_is_read(tmp_path: Path) -> None:
    pthReport = leave(tmp_path, context(STACK, CALLS))
    objFacts = Facts(dblAt=time.time())
    gameside.read_report(objFacts, pthReport)
    assert objFacts.strMessage == "Fatal error: [File:Unknown] [Line: 1240] Failed Save"
    assert objFacts.lstModules == ["MapUnlocker"]
    assert objFacts.dblRan == pytest.approx(420, abs=2)
    assert objFacts.strFolder == str(pthReport.parent)


def test_half_a_report_is_no_problem(tmp_path: Path) -> None:
    objFacts = Facts(dblAt=time.time())
    gameside.read_report(objFacts, leave(tmp_path, context("Out of memory &amp; more")[:140]))
    assert objFacts.strMessage == "Out of memory & more" or not objFacts.strMessage
    gameside.read_report(objFacts, tmp_path / "gone" / gameside.REPORT)
    assert judge(objFacts).strTitle


def test_only_new_reports_count(tmp_path: Path) -> None:
    objLayout = ServerLayout(tmp_path)
    assert gameside.reports(objLayout) == []
    pthOld, pthNew = leave(tmp_path, context(), "old"), leave(tmp_path, context(), "new")
    os.utime(pthOld, (1000, 1000))
    assert [pthReport for _, pthReport in gameside.reports(objLayout)] == [pthOld, pthNew]
    assert [pthReport for _, pthReport in gameside.reports(objLayout, 2000)] == [pthNew]


def test_the_last_lines_are_read(tmp_path: Path) -> None:
    pthLog = tmp_path / "server.log"
    strError = "error while loading shared libraries: libatomic.so.1: cannot open shared object file"
    pthLog.write_text("\n".join([*(f"line {intLine}" for intLine in range(100)), f"[2026.12.27][ 1]{strError}", ""]))
    objFacts = facts(intCode=127, dblStarted=time.time() - 2)
    gameside.read_log(objFacts, pthLog)
    assert len(objFacts.lstLog) == 60
    assert objFacts.lstNotes == [Note("The server's last words", strError)]
    objCase = judge(objFacts)
    assert (objCase.strCause, "libatomic.so.1" in objCase.strWhy) == ("missing_file", True)
    gameside.read_log(objFacts, None)
    gameside.read_log(objFacts, tmp_path / "gone.log")


def test_a_mod_that_complained_is_named(tmp_path: Path) -> None:
    objLayout = ServerLayout(tmp_path)
    pthLog = objLayout.binaries / "ue4ss" / "UE4SS.log"
    pthLog.parent.mkdir(parents=True)
    pthLog.write_text(
        "[2026-12-27 10:00:00] [Lua] all fine\n"
        "[2026-12-27 10:00:01] Error: [Lua::call_function] ...ue4ss\\Mods\\BetterDrops\\Scripts\\main.lua:7: nil value\n"
    )
    objFacts = facts()
    gameside.read_loader(objFacts, objLayout)
    assert len(objFacts.lstNotes) == 1
    assert objFacts.lstNotes[0].strText.startswith("The mod BetterDrops had an error: Error:")


# The computer


def test_windows_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(systemside, "WINDOWS", True)
    lstAsked = []

    def answer(lstCommand: list[str]) -> str:
        """Plays ``wevtutil``."""
        lstAsked.append(lstCommand)
        if lstCommand[2] == "Application":
            tupWhere = ("PalServer-Win64-Shipping-Cmd.exe", "1.0", "0", "MapUnlocker.dll", "1.0", "0", "c0000005", "1c2d")
            return event("Application Error", 1000, "notepad.exe", *tupWhere[1:]) + event(
                "Application Error", 1000, *tupWhere
            )
        return event("Microsoft-Windows-WHEA-Logger", 18, "") + event("disk", 153, "0") + event("disk", 9999, "0")

    objFacts = facts(blnWindows=True)
    systemside.read_system(objFacts, objFacts.dblAt - 90, answer)
    assert objFacts.intCode == 0xC0000005
    assert objFacts.lstModules == ["MapUnlocker"]
    assert [objNote.strMark for objNote in objFacts.lstNotes] == ["", "hardware", "disk"]
    assert "timediff(@SystemTime) <= 150000" in lstAsked[0][3]


def test_windows_names_what_ate_the_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(systemside, "WINDOWS", True)
    strEvent = (
        "<Event><System><Provider Name='Microsoft-Windows-Resource-Exhaustion-Detector'/><EventID>2004</EventID></System>"
        "<UserData><MemoryExhaustionInfo><ProcessInfo><Process_1><Name>PalServer-Win64-Shipping-Cmd.exe</Name><ID>12</ID>"
        "</Process_1><Process_2><Name>chrome.exe</Name></Process_2></ProcessInfo></MemoryExhaustionInfo></UserData></Event>"
    )
    objFacts = facts(blnWindows=True)
    systemside.read_system(objFacts, objFacts.dblAt - 90, lambda lstCommand: strEvent if lstCommand[2] == "System" else "")
    assert "PalServer-Win64-Shipping-Cmd.exe, chrome.exe" in objFacts.lstNotes[0].strText
    assert judge(objFacts).strCause == "memory"


@pytest.mark.parametrize("blnJournal", [True, False])
def test_linux_is_asked(monkeypatch: pytest.MonkeyPatch, blnJournal: bool) -> None:
    monkeypatch.setattr(systemside, "WINDOWS", False)
    monkeypatch.setattr(systemside, "MAC", False)
    strLines = (
        "2026-12-27T10:00:00 host kernel: Out of memory: Killed process 77 (PalServer-Linux) total-vm:30000000kB, "
        "anon-rss:15728640kB, file-rss:0kB\n"
        "2026-12-27T10:00:01 host kernel: EXT4-fs error (device sda1): ext4_find_entry\n"
    )
    objFacts = facts(intCode=-9)
    systemside.read_system(
        objFacts, objFacts.dblAt - 90, lambda lstCommand: strLines if (lstCommand[0] == "journalctl") == blnJournal else ""
    )
    assert {objNote.strMark for objNote in objFacts.lstNotes} == {"memory", "disk"}
    objCase = judge(objFacts)
    assert objCase.strCause == "memory"
    assert "15.0 GB" in objCase.strWhy


def test_a_linux_fault_names_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(systemside, "WINDOWS", False)
    monkeypatch.setattr(systemside, "MAC", False)
    strLine = "kernel: PalServer-Linux[77]: segfault at 0 ip 0000 sp 0000 error 4 in libsteam_api.so[7f00+1000]"
    objFacts = facts(intCode=-11)
    systemside.read_system(objFacts, objFacts.dblAt - 90, lambda _lstCommand: strLine)
    assert objFacts.lstModules == ["libsteam_api.so"]
    assert judge(objFacts).strCause == "palworld"


def test_a_mac_is_asked(tmp_path: Path) -> None:
    (tmp_path / "wineserver-2026.ips").write_text(
        '{"app_name":"wineserver"}\n'
        + json.dumps(
            {"procName": "wineserver", "exception": {"type": "EXC_BAD_ACCESS"}, "termination": {"indicator": "Killed: 9"}}
        )
    )
    (tmp_path / "JetsamEvent-2026.ips").write_text("{}\n{}")
    (tmp_path / "Safari-2026.ips").write_text("{}\n{}")
    (tmp_path / "wine-broken.ips").write_text("not a report")
    objFacts = facts()
    systemside._mac(objFacts, 0, (tmp_path, tmp_path / "gone"))
    assert sorted(objNote.strText for objNote in objFacts.lstNotes) == [
        "The Mac was running out of memory.",
        "wineserver failed: EXC_BAD_ACCESS, Killed: 9.",
    ]


def test_why_the_computer_went_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(systemside, "MAC", False)
    monkeypatch.setattr(systemside, "WINDOWS", True)
    strUpdates = event(
        "User32", 1074, "C:\\Windows\\servicing\\TrustedInstaller.exe (PC)", "PC", "Operating System: Upgrade"
    )
    assert systemside.why_down(600, lambda _lstCommand: strUpdates) == "updates"
    assert systemside.why_down(600, lambda _lstCommand: event("User32", 1074, "StartMenuExperienceHost.exe")) == ""
    assert systemside.why_down(600, lambda _lstCommand: event("Microsoft-Windows-Kernel-Power", 41) + strUpdates) == "power"
    assert systemside.why_down(600, lambda _lstCommand: "") == ""
    monkeypatch.setattr(systemside, "WINDOWS", False)
    assert systemside.why_down(600, lambda _lstCommand: "sshd: session opened\nCRON: done") == "power"
    assert systemside.why_down(600, lambda _lstCommand: "Reached target System Reboot.\nJournal stopped") == ""
    assert systemside.why_down(600, lambda _lstCommand: "") == ""


@pytest.mark.skipif(not systemside.WINDOWS, reason="Needs the event log of Windows")
def test_the_real_event_log_of_windows() -> None:
    """A program with the server's name really crashes, and Windows is asked about it."""
    pthCopy = Path(sys.base_prefix) / "PalServer-Try.exe"
    try:
        shutil.copyfile(Path(sys.base_prefix) / "python.exe", pthCopy)
    except OSError:
        pytest.skip("No program can be copied here")
    # A thread that starts where there is no code. Python cannot catch that. Test computers often tell their
    # programs to fail in silence, so that is undone first.
    strFall = (
        "import ctypes, time; ptr = ctypes.c_void_p; ctypes.windll.kernel32.SetErrorMode(0); "
        "ctypes.windll.kernel32.CreateThread(None, 0, ptr(4096), None, 0, None); time.sleep(60)"
    )
    try:
        intUsual = subprocess.CREATE_DEFAULT_ERROR_MODE
        intCode = subprocess.run([pthCopy, "-c", strFall], check=False, timeout=90, creationflags=intUsual).returncode
        assert intCode & 0xFFFFFFFF == 0xC0000005
        objFacts = facts(blnWindows=True)

        def noticed() -> bool:
            """Asks until Windows wrote it down."""
            objFacts.dblAt = time.time()
            systemside.read_system(objFacts, objFacts.dblAt - 120)
            return any("with code 0xc0000005" in objNote.strText for objNote in objFacts.lstNotes)

        try:
            until(noticed, 60)
        except AssertionError:
            for strLog in ("Application", "System"):
                print(strLog, systemside.ask(["wevtutil", "qe", strLog, "/f:text", "/rd:true", "/c:8", "/uni:false"]))
            raise
        assert objFacts.intCode == 0xC0000005
    finally:
        with contextlib.suppress(OSError):
            pthCopy.unlink()
    assert systemside.why_down(60) == ""


def test_asking_what_is_not_there() -> None:
    assert systemside.ask(["no-such-program-here"]) == ""


# What changed


def test_what_changed_is_told() -> None:
    objOld = Setup("100", {"Map": "1.0", "Old": ""}, {"UE4SS": "3.0"}, {"ExpRate": "1.000000", "PalSpawnNumRate": "1.0"})
    objNew = Setup("101", {"Map": "1.1", "New": ""}, {"UE4SS": "3.0"}, {"ExpRate": "2.000000", "PalSpawnNumRate": "1.0"})
    lstSaid = changes(objOld, objNew)
    assert lstSaid[:4] == [
        *("Mod Map went from 1.0 to 1.1", "Mod New was added", "Mod Old was taken out"),
        "Palworld went from build 100 to 101",
    ]
    assert lstSaid[4].startswith("World setting ")
    assert lstSaid[4].endswith("went from 1.000000 to 2.000000")
    assert changes(objNew, objNew) == []


# The answer

CAUSES = {
    "power": facts(lstNotes=[Note("", "", "power")]),
    "updates": facts(lstNotes=[Note("", "", "updates")]),
    "disk_full": facts(intFreeDisk=5 * 1024**2, strFolder="x", strMessage="Failed Save"),
    "memory": facts(intCode=137, intMemory=15 * GB, intTotalMemory=16 * GB),
    "stuck": facts(lstNotes=[Note("", "", "stuck")], lstMods=["Map"]),
    "missing_file": facts(intCode=0xC0000135 - 2**32, blnWindows=True, dblStarted=time.time() - 3, lstMods=["Map"]),
    "processor": facts(intCode=-4),
    "port": facts(dblStarted=time.time() - 20, lstLog=["Bind: Address already in use"]),
    "paldefender": facts(strFolder="x", lstModules=["PalDefender"]),
    "not_saved": facts(strFolder="x", strMessage="Fatal error: Failed Save"),
    "world": facts(dblStarted=time.time() - 60, strMessage="Assertion failed: WorldSaveData"),
    "mod": facts(strFolder="x", lstMods=["Map Unlocker"], lstModules=["MapUnlocker"]),
    "server_files": facts(strMessage="Corrupt data found in pak file"),
    "hardware": facts(lstNotes=[Note("", "", "hardware")], intCode=-11),
    "closed": facts(intCode=-15),
    "hang": facts(lstNotes=[Note("", "", "hang")], blnWindows=True, intCode=1),
    "update": facts(strFolder="x", lstChanges=["Palworld went from build 1 to 2"], lstMods=["Map"]),
    "palworld": facts(intCode=-11),
    "unknown": facts(),
}


@pytest.mark.parametrize("strCause", CAUSES)
def test_every_cause_is_recognized(strCause: str) -> None:
    """Each one is found, explained in whole sentences, and leads only to pages that exist."""
    from xkpal.ui.pages import PAGES

    objCase = judge(CAUSES[strCause])
    assert objCase.strCause == strCause
    assert objCase.strWhy.endswith(".")
    assert "  " not in objCase.strWhy
    assert objCase.lstSteps
    setPages = {objEntry.strId for objEntry in PAGES if objEntry} | {""}
    # What comes after the colon is a tab of the page.
    assert {strPage.partition(":")[0] for _, strPage in objCase.lstSteps} <= setPages


def test_a_new_mod_is_suspected_but_not_accused() -> None:
    objCase = judge(facts(lstMods=["Map"], lstChanges=["Mod Map was added"], dblStarted=time.time() - 300))
    assert objCase.strTitle == "Probably a mod"
    assert (
        judge(facts(lstMods=["Map"], lstChanges=["Mod Map was added"], dblStarted=time.time() - 9000)).strCause == "unknown"
    )


def test_the_same_crash_is_recognized(tmp_path: Path) -> None:
    objBook = Casebook(tmp_path / "crashes.json")
    for intLine in (3, 77):
        objBook.add(judge(facts(strFolder="x", strMessage=f"Fatal error: [Line: {intLine}] at 0x7ff{intLine}")))
    objBook.add(judge(facts(intCode=-15)))
    objAgain = Casebook(tmp_path / "crashes.json")
    objFirst = objAgain.all()[-1]
    assert objAgain.again(objFirst.strMark, 0) == 2
    assert objAgain.again(objFirst.strMark, time.time() + 9) == 0
    for _ in range(50):
        objAgain.add(objFirst)
    assert len(objAgain.all()) == 40
    (tmp_path / "crashes.json").write_text('[{"strange": 1}, 7]')
    assert Casebook(tmp_path / "crashes.json").all() == []


# With a server


def crash(bench: Bench, **dicHow: object) -> None:
    """Makes the stand-in server fall over the way the real one does."""
    (bench.pthRoot / "crash.json").write_text(json.dumps(dicHow))


def test_a_crash_is_explained(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """From the fall to the answer, with the report, the last lines and what changed."""
    monkeypatch.setattr(part, "read_system", lambda *_tupAll: None)
    monkeypatch.setattr(part, "WELL", 0)
    bench.enable("crash_detective")
    bench.up()
    objDetective = bench.objEngine.objFeatures.get("crash_detective")
    until(lambda: bench.objEngine.objPaths.last_good.exists())
    assert bench.objEngine.objPaths.server_up.exists()
    bench.objEngine.stop_server()
    until(lambda: bench.objEngine.objSnapshot.enmState == "stopped" and not bench.objEngine.busy)
    until(lambda: not bench.objEngine.objPaths.server_up.exists())
    assert bench.objEngine.change_world_settings({"ExpRate": "3.000000"})

    monkeypatch.setattr(part, "WELL", 9999)
    bench.up()
    crash(bench, code=139, report=context("Fatal error: something broke"), say="signal 11 caught")
    until(lambda: objDetective.cases(), 40)
    objCase = objDetective.cases()[0]
    assert objCase.strCause == "palworld"
    assert any("Experience" in strChange or "ExpRate" in strChange for strChange in objCase.lstChanges)
    assert objCase.lstLog[-1].endswith("signal 11 caught")
    assert ["Palworld's crash report", "Fatal error: something broke"] in objCase.lstClues
    assert Path(objCase.strFolder).is_dir()
    until(lambda: any(objEvent.strKind is Kind.CRASH_REASON for objEvent in bench.lstEvents))
    lstTitles = bench.titles()
    assert lstTitles.index("Server crashed") < lstTitles.index("Palworld itself failed")


def test_a_server_that_never_gets_ready(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """It runs and does not answer. That is told once, and nothing is stopped."""
    monkeypatch.setattr(part, "read_system", lambda *_tupAll: None)
    monkeypatch.setattr(part, "STUCK", 1)
    bench.enable("crash_detective")
    (bench.pthRoot / "frozen").touch()
    bench.objEngine.start_server()
    until(lambda: "The server started but never got ready" in bench.titles(), 40)
    time.sleep(1)
    assert bench.titles().count("The server started but never got ready") == 1
    assert bench.objEngine.objSnapshot.running
    (bench.pthRoot / "frozen").unlink()


def test_a_stop_is_no_crash(bench: Bench) -> None:
    bench.enable("crash_detective")
    bench.up()
    objDetective = bench.objEngine.objFeatures.get("crash_detective")
    bench.objEngine.stop_server()
    until(lambda: bench.objEngine.objSnapshot.enmState == "stopped")
    assert objDetective.cases() == []


def test_old_reports_are_explained_once(bench: Bench) -> None:
    leave(bench.pthRoot, context("Fatal error: Failed Save"))
    bench.enable("crash_detective")
    until(lambda: (objPart := bench.objEngine.objFeatures.get("crash_detective")) and objPart.cases())
    objDetective = bench.objEngine.objFeatures.get("crash_detective")
    assert [objCase.strCause for objCase in objDetective.cases()] == ["not_saved"]
    # Those are old news, so nobody is alarmed.
    assert not any(objEvent.strKind is Kind.CRASH_REASON for objEvent in bench.lstEvents)


def test_a_power_cut_is_noticed_afterwards(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    pthUp = bench.objEngine.objPaths.server_up
    pthUp.write_text(json.dumps({"started": 1000.0}))
    os.utime(pthUp, (8200, 8200))
    monkeypatch.setattr(part, "why_down", lambda _intSeconds: "power")
    bench.enable("crash_detective")
    until(lambda: "The computer went off while the server was running" in bench.titles())
    objCase = bench.objEngine.objFeatures.get("crash_detective").cases()[0]
    assert (objCase.dblAt, objCase.dblRan) == (8200, 7200)
    assert not pthUp.exists()


def test_the_problem_report_has_the_crashes(bench: Bench, tmp_path: Path) -> None:
    bench.enable("crash_detective")
    until(lambda: bench.objEngine.objFeatures.get("crash_detective"))
    objCase = Case("1", time.time(), "x", "A title", "Why.", lstLog=["steam_76561198000000001 from 203.0.113.9"])
    objCase.strFolder = "C:\\Users\\Someone\\Crashes"
    bench.objEngine.objFeatures.get("crash_detective").objBook.add(objCase)
    pthZip = tmp_path / "report.zip"
    report.save(bench.objEngine, pthZip)
    with zipfile.ZipFile(pthZip) as objZip:
        strText = objZip.read("crashes.txt").decode()
    assert "A title" in strText
    assert "steam_[id] from [address]" in strText


# In the window


def test_the_page_explains_a_crash(bench: Bench, window, answers) -> None:
    """The newest is open by itself, a step leads to its page, and everything can be copied and forgotten."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QPushButton

    bench.enable("crash_detective")
    until(lambda: bench.objEngine.objFeatures.get("crash_detective"))
    objBook = bench.objEngine.objFeatures.get("crash_detective").objBook
    objOld, objNew = judge(facts(intCode=-15)), judge(CAUSES["memory"])
    objOld.dblAt, objOld.strId = objOld.dblAt - 9000, "old"
    objBook.add(objOld)
    objBook.add(objNew)
    window.open("console:Crashes")
    pnlCrashes = window.page.pnlCrashes
    spin(lambda: "The server ran out of memory" in words(pnlCrashes))
    pnlCrashes._copy(objNew)
    assert "The server ran out of memory" in QGuiApplication.clipboard().text()

    pnlCrashes.tblCases.tblView.selectRow(1)
    assert "Something closed the server" in words(pnlCrashes._wgtCase)
    objNews = judge(facts(intCode=-11))
    objNews.strId = "news"
    objBook.add(objNews)
    # Somebody reads another one, so the news must not push it aside.
    pnlCrashes._news("news")
    assert "Something closed the server" in words(pnlCrashes._wgtCase)
    pnlCrashes.tblCases.tblView.selectRow(1)
    btnStep = next(btnOne for btnOne in pnlCrashes._wgtCase.findChildren(QPushButton) if btnOne.text() == "Tune-up")
    btnStep.click()
    assert window.strCurrent == "tuneup"

    window.open("console:Crashes")
    answers.append(lambda _objDialog: True)
    window.page.pnlCrashes._forget()
    assert objBook.all() == []
    assert "No crash was seen" in words(window.page.pnlCrashes)


def test_a_server_that_waits_at_an_error_window() -> None:
    """The mod that complained at this start is named. Without mods it is about the server's own files."""
    objNote = Note("A window of the server", "Corrupt data found", "window")
    objCase = judge(
        facts(
            strMessage="Corrupt data found",
            lstNotes=[objNote],
            lstMods=["Good", "Elements"],
            lstComplained=["Elements"],
            lstChanges=["Mod Elements was added"],
        )
    )
    assert objCase.strCause == "window" and "Corrupt data found" in objCase.strWhy
    assert "turn Elements off" in objCase.lstSteps[0][0] and objCase.lstSteps[0][1] == "mods"
    objCase = judge(facts(strMessage="Corrupt data found", lstNotes=[objNote]))
    assert objCase.lstSteps[0][1] == "server"


def test_the_window_is_told_once_and_not_as_a_slow_start_too(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """The server runs, does not answer, and has an error on the screen."""
    from xkpal.core.parts import detective

    monkeypatch.setattr(detective, "_GLANCE", 0.1)
    monkeypatch.setattr(detective, "message", lambda _prcServer: "Message: Corrupt data found")
    bench.up()
    (bench.pthRoot / "frozen").touch()
    bench.enable("crash_detective")
    until(lambda: "The server waits at an error window" in bench.titles(), 60)
    monkeypatch.setattr(detective, "STUCK", 0)
    time.sleep(1.5)
    assert bench.titles().count("The server waits at an error window") == 1
    assert "The server started but never got ready" not in bench.titles()


@pytest.mark.skipif(not WINDOWS, reason="Only Windows has these windows")
def test_a_real_message_window_is_read() -> None:
    """Another program shows a message, and only that program's message is read, without its button."""
    strCode = "import ctypes; ctypes.windll.user32.MessageBoxW(None, 'Corrupt data found, please verify', 'Broken', 0)"
    with subprocess.Popen([sys.executable, "-c", strCode]) as prcOther:
        try:
            until(lambda: windowside.message(psutil.Process(prcOther.pid)))
            assert windowside.message(psutil.Process(prcOther.pid)) == "Broken: Corrupt data found, please verify"
            assert windowside.message(psutil.Process()) in ("", "Broken: Corrupt data found, please verify")
        finally:
            for prcOne in [*psutil.Process(prcOther.pid).children(recursive=True), psutil.Process(prcOther.pid)]:
                prcOne.kill()


def test_look_leaves_out_what_is_off() -> None:
    lstMods = [
        Shown((Mod(strName, strKind, Path(strName), blnEnabled=blnOn, strVersion=strVersion),))
        for strName, strKind, blnOn, strVersion in (
            *(("Map", "Script mod", True, "1"), ("Off", "Script mod", False, "1")),
            ("Keybinds", OWN, True, ""),
            ("UE4SS", "Mod loader", True, ""),
        )
    ]
    objSetup = look(lstMods, "7", None, {"UE4SS": "3.1"})
    assert (objSetup.dicMods, objSetup.dicAddons) == ({"Map": "1"}, {"UE4SS": "3.1"})
