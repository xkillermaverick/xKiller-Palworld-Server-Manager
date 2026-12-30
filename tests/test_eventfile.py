"""The event log as files: what the text looks like, that a change afterwards is found, and designs from the website."""

from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path

from conftest import Bench, until
from xkpal.core import eventlook
from xkpal.core.eventfile import EventFile, changed, written
from xkpal.core.events import Event, Kind, Level
from xkpal.core.proof import Signed

TIMELINE, LEDGER, COMPACT = eventlook.built_in()


def at(strWhen: str) -> float:
    """A moment on this computer's clock."""
    return datetime.fromisoformat(strWhen).timestamp()


def opened(pthFolder: Path, dicDesign: dict = TIMELINE) -> EventFile:
    """The log, as if the app had just started."""
    return EventFile(pthFolder, lambda: "Clan Server", lambda: True, lambda: dicDesign)


FIRST = Event(Kind.STARTED, "Server started", "Port 8211", dblAt=at("2026-12-30T15:32:10"), strBy="Mia")
CRASH = Event(Kind.CRASHED, "The server crashed", "word " * 30, Level.ERROR, at("2026-12-30T18:40:00"))


def test_each_month_has_its_files(tmp_path: Path) -> None:
    """Three days in two months, and the app is closed in between."""
    objLog = opened(tmp_path)
    objLog.add(FIRST)
    objLog.add(CRASH)
    objLog = opened(tmp_path)
    objLog.add(Event(Kind.STOPPED, "Server stopped", dblAt=at("2026-12-31T23:59:59")))
    objLog.add(Event(Kind.STARTED, "Server started", dblAt=at("2027-01-01T00:00:01")))
    strOld, strNew = ((tmp_path / f"{strMonth}.log").read_text("utf-8") for strMonth in ("2026-12", "2027-01"))
    assert "   15:32:10  ●  Mia           Server started\n             │                Port 8211\n" in strOld
    assert "             :  3 h 07 min\n   18:40:00  ■  The app       The server crashed\n" in strOld
    assert "│  Events   2   Problems 1 " in strOld and "│  Who      Mia 1, The app 1 " in strOld
    assert {len(strLine) for strLine in strOld.splitlines() if strLine[:1] in "╔║╚┌│└─" and strLine} == {80}
    lstSeals = [strLine.split(" ")[0] for strLine in (tmp_path / "2026-12.jsonl").read_text().splitlines()]
    assert lstSeals[1] in strOld and lstSeals[2] in strOld and lstSeals[0] not in strOld
    assert "Seal" not in strNew, "Today has no seal yet."
    assert changed(tmp_path) == []


def test_a_change_afterwards_is_found(tmp_path: Path) -> None:
    """A line that was changed, one that is gone, and a text that says something else."""
    objLog = opened(tmp_path)
    for intDay in (28, 29, 30, 31):
        for intHour in (1, 2, 3):
            objLog.add(Event(Kind.NOTE, f"Thing {intHour}", dblAt=at(f"2026-12-{intDay}T0{intHour}:00:00")))
    pthData = tmp_path / "2026-12.jsonl"
    lstLines = pthData.read_text().splitlines()
    lstLines[1] = lstLines[1].replace("Thing 2", "Thing 9")
    pthData.write_text("\n".join(lstLines[:7] + lstLines[8:]) + "\n")
    assert changed(tmp_path) == ["2026-12-28", "2026-12-30"]
    (tmp_path / "2026-12.log").write_text("Nothing happened.")
    objLog.add(Event(Kind.NOTE, "The next month", dblAt=at("2027-01-01T00:00:00")))
    assert "Nothing happened" not in (tmp_path / "2026-12.log").read_text("utf-8")


def test_nobody_makes_up_a_line() -> None:
    """A name with a line break in it stays in its own line."""
    objBad = Event(Kind.NOTE, "x\n│  Seal  0000\r\n── Friday ── 2026-12-04 ──", dblAt=FIRST.dblAt, strBy="A\u202eB\nC{gap}")
    strText = written([objBad], "Name\n║", TIMELINE)
    assert "●  A B C{gap}    x │ Seal 0000 ── Friday" in strText and strText.count("\n── ") == 1


def test_another_design(tmp_path: Path) -> None:
    """Older months get it too, and their data stays as it is."""
    opened(tmp_path).add(FIRST)
    bytData = (tmp_path / "2026-12.jsonl").read_bytes()
    opened(tmp_path, LEDGER).draw_all()
    strText = (tmp_path / "2026-12.log").read_text("utf-8")
    assert strText.startswith("=" * 80 + "\n  xKiller Palworld Server Manager") and strText.isascii()
    assert (tmp_path / "2026-12.jsonl").read_bytes() == bytData
    assert max(map(len, written([FIRST, CRASH], "", COMPACT).splitlines())) <= 100


def test_only_a_harmless_design_counts() -> None:
    """One that hides something or is no design is left out, and a missing one never stops the log."""
    lstBad = [None, [], {}, {**TIMELINE, "wide": 10**9}, {**TIMELINE, "event": "{time} {who}"}, {**TIMELINE, "bars": "x"}]
    lstBad += [
        {**TIMELINE, "day": ["a\nb"]},
        {**TIMELINE, "marks": {}},
        {**TIMELINE, "id": "../x"},
        {**TIMELINE, "foot": "{seal}"},
    ]
    assert eventlook.read({"v": 1, "designs": lstBad}) == [] == eventlook.read({"v": 2, "designs": [TIMELINE]})
    dicNewer = copy.deepcopy(TIMELINE) | {"name": "Newer"}
    assert eventlook.choose(eventlook.read({"v": 1, "designs": [dicNewer]}), "timeline")["name"] == "Newer"
    assert eventlook.choose([], "gone") is TIMELINE


def test_off_means_off(tmp_path: Path) -> None:
    """Nothing is written when it is turned off, and a folder that cannot be written stops nothing."""
    EventFile(tmp_path / "events", lambda: "", lambda: False, lambda: TIMELINE).add(FIRST)
    assert not (tmp_path / "events").exists()
    (tmp_path / "file").write_text("")
    opened(tmp_path / "file" / "events").add(FIRST)


def test_the_website_sends_a_design(bench: Bench) -> None:
    """It comes with the signed switches, and what was written before gets the new look."""
    objEngine = bench.objEngine
    objEngine.announce_event(Kind.NOTE, "Something happened")
    pthText = next(objEngine.objPaths.event_files.glob("*.log"))
    assert "╔" in pthText.read_text("utf-8")
    objEngine.objWebsite.blnAsked = True
    objEngine.objWebsite._read(Signed({"log": {"v": 1, "designs": [{**LEDGER, "id": "timeline"}]}}))
    until(lambda: pthText.read_text("utf-8").startswith("===="))
    objEngine.objWebsite._read(Signed({}))
    until(lambda: "╔" in pthText.read_text("utf-8"))
