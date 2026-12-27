"""The protection watch: what looks like an attack or a break-in, and what does not."""

from __future__ import annotations

import socket
import sys
from pathlib import Path

import psutil
import pytest

from conftest import Bench, spin, until, words
from xkpal.core.events import Kind
from xkpal.core.layout import LINUX
from xkpal.core.parts import watch
from xkpal.core.watching import gates, openings, packets
from xkpal.core.watching.gates import Gates, Visit
from xkpal.core.watching.packets import Count, Packets, Rate
from xkpal.core.watching.programs import CHANGED, GONE, NEW, Programs

STRANGER = "8.8.4.4"
_REFUSED = "[2026-12-27 01:02:03] [LOG] REST accessed endpoint /v1/api/info Unauthorized"


# Who comes to the control ports


@pytest.mark.parametrize(
    ("strAddress", "blnOutside"),
    [
        ("8.8.4.4", True),
        ("192.168.1.4", False),
        ("127.0.0.1", False),
        ("2001:4860::1", True),
        ("fe80::1", False),
        ("x", False),
    ],
)
def test_what_belongs_to_the_internet(strAddress: str, blnOutside: bool) -> None:
    """This computer and this network are at home."""
    assert gates.outside(strAddress) is blnOutside


def test_only_strangers_from_outside_are_told() -> None:
    """A known address or range is no stranger, and a wrong entry in the list does no harm."""
    objGates = Gates()
    lstCame = [Visit(strFrom, 8212, 5000, True) for strFrom in (STRANGER, "192.168.1.4", "9.9.9.9", "1.1.1.1")]
    objGates.note(lstCame, 0)
    assert objGates.strangers(["9.9.9.0/24", " 1.1.1.1 ", "nonsense"]) == [STRANGER]
    assert gates.plain_address("::ffff:8.8.4.4") == STRANGER and gates.plain_address("fe80::1%eth0") == "fe80::1"


def test_each_connection_counts_once_for_five_minutes() -> None:
    """A connection that stays is one, a new one from the same address is another."""
    objGates = Gates()
    for intLook in range(4):
        objGates.note([Visit(STRANGER, 8212, 5000, True), Visit(STRANGER, 8212, 6000 + intLook, False)], intLook * 15)
    objVisitor = objGates.dicVisitors[STRANGER]
    assert len(objVisitor.dicSeen) == 5 and objVisitor.intOpen == 1
    objGates.note([], 60)
    assert objVisitor.intOpen == 0
    objGates.note([], 1000)
    assert not objGates.dicVisitors


def test_wrong_passwords_in_the_log() -> None:
    """Only refused questions count, and only for five minutes. A server without a password refuses everybody."""
    objGates = Gates()
    lstLines = [_REFUSED, _REFUSED, "[x] [LOG] REST accessed endpoint /v1/api/info", f"{_REFUSED} (AdminPassword is empty)"]
    assert objGates.read(lstLines, 10) == 2 and objGates.wrong(20) == 2 and objGates.wrong(500) == 0


def test_the_systems_list_of_connections() -> None:
    """A real connection is found by its port."""
    with socket.create_server(("127.0.0.1", 0)) as sckServer:
        intPort = sckServer.getsockname()[1]
        # A Mac only lists a connection of a program once the program has taken it.
        with socket.create_connection(("127.0.0.1", intPort)) as sckGuest, sckServer.accept()[0]:
            # On a Mac, only an administrator may ask about the whole computer.
            lstFound = gates.visits(psutil.Process() if sys.platform == "darwin" else None, {intPort})
            assert [(objVisit.strAddress, objVisit.intFrom) for objVisit in lstFound] == [
                ("127.0.0.1", sckGuest.getsockname()[1])
            ]


# Floods


def test_what_is_a_flood() -> None:
    """Much traffic with a healthy server is a download. Packets that are thrown away, or a slow server, are not."""
    assert not Rate(50_000, 0).flood(4, 58)
    assert Rate(50_000, 0).flood(4, 11)
    assert Rate(3_000, 900).flood(4, 58)
    assert not Rate(12_000, 0).flood(32, 12)
    assert not Rate(50_000, 0).flood(4, 0)


def test_packets_for_each_second() -> None:
    """The first look, a long pause and a counter that began again say nothing."""
    objPackets = Packets()
    assert objPackets.rate(Count(1000, 0), 100) is None
    assert objPackets.rate(Count(4000, 30), 110) == Rate(300, 3)
    assert objPackets.rate(Count(10, 0), 120) is None
    assert objPackets.rate(Count(5000, 0), 900) is None
    assert objPackets.rate(None, 910) is None


def test_this_systems_own_counters() -> None:
    """The counter goes up when something arrives. A Mac has none."""
    objBefore = packets.read(8211)
    if objBefore is None:
        pytest.skip("This system has no counters")
    with (
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sckEar,
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sckOut,
    ):
        sckEar.bind(("127.0.0.1", 0))
        for _ in range(50):
            sckOut.sendto(b"x", sckEar.getsockname())
            sckEar.recv(10)
    assert packets.read(8211).intArrived >= objBefore.intArrived + 50


# Program files


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """A small server folder."""
    pthRoot = tmp_path / "server"
    for strName in ("PalServer.sh", "Pal/Binaries/game.so", "Pal/Saved/hidden.exe", "Pal/readme.txt"):
        (pthRoot / strName).parent.mkdir(parents=True, exist_ok=True)
        (pthRoot / strName).write_text(strName)
    return pthRoot


def test_a_changed_file_is_told_once_and_stays_until_it_is_fine(folder: Path, tmp_path: Path) -> None:
    """The first look only learns. Worlds, settings and texts are not program files."""
    objPrograms = Programs(tmp_path / "watched.json")
    assert objPrograms.look(folder, "1", {}, blnThorough=True) == []
    assert set(objPrograms.known().dicMarks) == {"PalServer.sh", "Pal/Binaries/game.so"}
    (folder / "Pal/Binaries/game.so").write_text("something else")
    (folder / "extra.dll").write_text("new")
    (folder / "PalServer.sh").unlink()
    (folder / "Pal/Saved/hidden.exe").write_text("other")
    dicFound = {objOne.strFile: objOne.strWhat for objOne in objPrograms.look(folder, "1", {}, blnThorough=False)}
    assert dicFound == {"Pal/Binaries/game.so": CHANGED, "extra.dll": NEW, "PalServer.sh": GONE}
    assert objPrograms.look(folder, "1", {}, blnThorough=True) == []
    assert len(objPrograms.known().lstChanges) == 3
    objPrograms.settle("extra.dll")
    assert len(objPrograms.known().lstChanges) == 2
    objPrograms.settle()
    assert objPrograms.known().lstChanges == []


def test_a_change_with_the_same_size_and_time_is_found_by_a_thorough_look(folder: Path, tmp_path: Path) -> None:
    """Somebody who hides a change sets the time back. Reading the whole file finds it."""
    import os

    objPrograms = Programs(tmp_path / "watched.json")
    objPrograms.look(folder, "1", {}, blnThorough=True)
    pthFile = folder / "PalServer.sh"
    objTimes = pthFile.stat()
    pthFile.write_text("EvilServer.s")
    os.utime(pthFile, ns=(objTimes.st_atime_ns, objTimes.st_mtime_ns))
    assert objPrograms.look(folder, "1", {}, blnThorough=False) == []
    assert [objOne.strFile for objOne in objPrograms.look(folder, "1", {}, blnThorough=True)] == ["PalServer.sh"]


def test_updates_of_the_game_and_of_mods_explain_their_own_files_only(folder: Path, tmp_path: Path) -> None:
    """An update from Steam explains the game's files, but not a change in a mod that kept its version."""
    objPrograms = Programs(tmp_path / "watched.json")
    pthGame, pthMod = folder / "PalServer.sh", folder / "mod.dll"
    pthMod.write_text("mod one")
    objPrograms.look(folder, "1", {"mod.dll": "Mod 1"}, blnThorough=True)

    pthGame.write_text("the game, updated")
    assert objPrograms.look(folder, "2", {"mod.dll": "Mod 1"}, blnThorough=True) == []
    pthMod.write_text("mod two!")
    assert objPrograms.look(folder, "2", {"mod.dll": "Mod 2"}, blnThorough=True) == []
    pthMod.write_text("somebody else's")
    assert [objOne.strFile for objOne in objPrograms.look(folder, "3", {"mod.dll": "Mod 2"}, blnThorough=True)] == [
        "mod.dll"
    ]
    pthMod.unlink()
    assert objPrograms.look(folder, "3", {}, blnThorough=True) == []


def test_a_broken_list_and_another_server_begin_again(folder: Path, tmp_path: Path) -> None:
    """Neither is a reason for an alarm."""
    objPrograms = Programs(tmp_path / "watched.json")
    objPrograms.look(folder, "1", {}, blnThorough=True)
    (tmp_path / "watched.json").write_text('{"marks": 3}')
    assert objPrograms.look(folder, "1", {}, blnThorough=True) == []
    folder.rename(tmp_path / "moved")
    assert objPrograms.look(tmp_path / "moved", "1", {}, blnThorough=True) == []


def test_mods_that_appear(tmp_path: Path) -> None:
    """The first look learns which are there."""
    objPrograms = Programs(tmp_path / "watched.json")
    assert objPrograms.new_mods(["One"]) == []
    assert objPrograms.new_mods(["One", "Two"]) == ["Two"]
    assert objPrograms.new_mods(["Two"]) == [] and objPrograms.new_mods(["One", "Two"]) == ["One"]


# What stands open


@pytest.mark.parametrize(
    ("strPassword", "blnWeak"),
    [
        ("", True),
        ("admin", True),
        ("Palworld123!", True),
        ("1234567890123", True),
        ("aaaaaaaaaaaaaa", True),
        ("kT7-pine-Roof", False),
    ],
)
def test_passwords_that_are_easy_to_guess(strPassword: str, blnWeak: bool) -> None:
    """Short ones, numbers only, and the words everybody tries first."""
    assert openings.weak(strPassword) is blnWeak


def test_what_stands_open(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each finding goes away once it is dealt with."""
    monkeypatch.setattr(openings, "all_rights", lambda: False)
    # Missing backups have a test of their own.
    monkeypatch.setattr(openings, "_way_back", lambda _objEngine: [])
    objEngine = bench.objEngine
    objEngine.change_world_settings({"AdminPassword": '"kT7-pine-Roof"', "ServerPassword": '"friends"'})
    assert openings.find(objEngine) == []
    objEngine.change_world_settings({"ServerPassword": '"kT7-pine-Roof"'})
    assert ["also the admin" in objOne.strTitle for objOne in openings.find(objEngine)] == [True]
    objEngine.change_world_settings({"ServerPassword": '""', "AdminPassword": '"admin1"'})
    assert ["easy to guess" in objOne.strTitle for objOne in openings.find(objEngine)] == [True]
    objEngine.change_world_settings({"AdminPassword": '"kT7-pine-Roof"'})
    monkeypatch.setattr(openings, "all_rights", lambda: True)
    # On Windows the app starts the server without them, so there is nothing to say.
    lstExpected = [True] if LINUX else []
    assert ["The server runs as" in objOne.strTitle for objOne in openings.find(objEngine)] == lstExpected


# With a server


def begin(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Starts the server and the watch, which then looks at every round."""
    monkeypatch.setattr(watch, "EVERY", 0.1)
    bench.up()
    bench.enable("protection_watch")
    until(lambda: bench.objEngine.objFeatures.get("protection_watch"))
    objWatch = bench.objEngine.objFeatures.get("protection_watch")
    until(lambda: objWatch.objPrograms.known().dicMarks and objWatch._blnTailReady)


def told(bench: Bench) -> list[str]:
    """What the watch told."""
    return [f"{objEvent.strTitle}. {objEvent.strDetail}" for objEvent in bench.lstEvents if objEvent.strKind == Kind.WATCH]


def test_a_quiet_server_is_no_reason_to_say_anything(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """The app itself asks the server all the time, and that is not an attack."""
    begin(bench, monkeypatch)
    objWatch = bench.objEngine.objFeatures.get("protection_watch")
    setLooks: set[float] = set()
    until(lambda: setLooks.add(objWatch._dblLooked) or len(setLooks) > 3)
    assert told(bench) == []


def test_wrong_passwords_and_strangers_are_told_once(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Guesses in the log, a stranger who looks, and one who keeps trying."""
    lstVisits: list[Visit] = []
    begin(bench, monkeypatch)
    monkeypatch.setattr(
        gates,
        "visits",
        lambda _prcServer, dicPorts: [Visit(strWho, min(dicPorts), intFrom, True) for strWho, intFrom in lstVisits],
    )
    with bench.objEngine.objProcess.pthLogFile.open("a", encoding="utf-8") as filLog:
        filLog.write(f"{_REFUSED}\n" * 6)
    until(lambda: any("guessing your admin password" in strOne and "6 wrong" in strOne for strOne in told(bench)))
    lstVisits.append((STRANGER, 5000))
    until(lambda: any(f"{STRANGER} reached your server's REST port" in strOne for strOne in told(bench)))
    lstVisits += [(STRANGER, 6000 + intNumber) for intNumber in range(40)]
    until(lambda: any(f"{STRANGER} keeps knocking" in strOne for strOne in told(bench)))
    until(lambda: any(f"{STRANGER} holds 41 connections" in strOne for strOne in told(bench)))
    lstVisits += [(f"8.8.8.{intNumber}", 7000) for intNumber in range(20)]
    until(lambda: any("Many strangers" in strOne for strOne in told(bench)))
    lstVisits.append(("8.8.7.1", 7000))
    until(lambda: "8.8.7.1" in bench.objEngine.objFeatures.get("protection_watch")._objGates.dicVisitors)
    assert len(told(bench)) == 7


def test_a_changed_program_and_a_started_one(bench: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both are told, stay on the page, and go away when the user says they are fine."""
    from PySide6.QtWidgets import QPushButton

    begin(bench, monkeypatch)
    objWatch = bench.objEngine.objFeatures.get("protection_watch")
    monkeypatch.setattr(watch.programs, "started", lambda _prcServer: ["miner"])
    (bench.pthRoot / "Engine").mkdir(exist_ok=True)
    (bench.pthRoot / "Engine" / "helper.so").write_text("a stranger")
    # As if an hour had passed.
    objWatch._dblFiles = 0.0
    until(lambda: any("helper.so is new in the server folder" in strOne for strOne in told(bench)))
    until(lambda: any("another program: miner" in strOne for strOne in told(bench)))
    window.open("protection")
    pnlWatch = window.page.pnlWatch
    spin(lambda: all(strOne in words(pnlWatch.pnlDoubts) for strOne in ("miner", "Engine/helper.so")))
    assert "helper.so is new" in words(pnlWatch.pnlNoticed)
    for strName in ("miner", "helper.so"):
        next(
            btnOne
            for btnOne in pnlWatch.pnlDoubts.findChildren(QPushButton)
            if btnOne.text() == "It is fine" and btnOne.accessibleDescription() == strName
        ).click()
        spin(lambda strName=strName: strName not in words(pnlWatch.pnlDoubts))
    assert objWatch.objPrograms.known().lstStarted == ["miner"] and objWatch.lstStarted == []
    assert not pnlWatch.pnlDoubts.isVisible()


def test_the_page_leads_to_what_stands_open(bench: Bench, window) -> None:
    """The button beside a weak password opens the world settings."""
    from PySide6.QtWidgets import QPushButton

    bench.objEngine.change_world_settings({"AdminPassword": '"admin1"'})
    window.open("protection")
    pnlWatch = window.page.pnlWatch
    spin(lambda: "easy to guess" in words(pnlWatch.pnlOpen))
    next(btnOne for btnOne in pnlWatch.pnlOpen.findChildren(QPushButton) if btnOne.text() == "Change it").click()
    assert window.strCurrent == "world"
