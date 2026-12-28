"""Virus scanners: what they say is understood, suspicious files are held back, and the user has the last word."""

from __future__ import annotations

import os
import sys
import zipfile
from pathlib import Path

import pytest

from conftest import Bench, until
from xkpal.core import macpackage, packages
from xkpal.core.download import HeldBack
from xkpal.core.heldback import HeldFiles
from xkpal.core.scanners import Answer, ClamAv, Defender, Said, ScannerError, Threat, clamav, defender
from xkpal.core.scanners.virustotal import VirusTotal
from xkpal.core.tasks import Task
from xkpal.core.transfers import Order, Stage

# A harmless line that every scanner reports on purpose. In two parts, so that this file itself is not reported.
EICAR = r"X5O!P%@AP[4\PZX54(P^)7CC)7}" + "$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
BAD = b"THIS FILE IS BAD"
# Stands in for ClamAV: warns about every file with that in it, and says nothing about the others.
STAND_IN = """#!{python}
import pathlib, sys
if "--version" in sys.argv:
    print("ClamAV 1.5.5/27800/Sun Dec 27 2026")
    sys.exit(0)
place = next(word.split("=", 1)[1] for word in sys.argv if word.startswith("--file-list="))
found = 0
for line in pathlib.Path(place).read_text().splitlines():
    start = pathlib.Path(line)
    for file in sorted(start.rglob("*")) if start.is_dir() else [start]:
        if file.is_file() and b"THIS FILE IS BAD" in file.read_bytes():
            print(f"{{file}}: Test.Bad FOUND")
            found = 1
sys.exit(found)
"""


def stand_in(objClam: ClamAv) -> None:
    """Puts the stand-in where the app keeps its own ClamAV, with a list of viruses."""
    objClam.pthOwn.mkdir(parents=True)
    pthProgram = objClam.pthOwn / "clamscan"
    pthProgram.write_text(STAND_IN.format(python=sys.executable))
    pthProgram.chmod(0o755)
    objClam.pthSigns.mkdir()
    for strName in ("main.cvd", "daily.cvd"):
        (objClam.pthSigns / strName).write_text("signs")


@pytest.fixture
def guarded(bench: Bench) -> Bench:
    """An engine with ClamAV switched on."""
    stand_in(ClamAv(bench.objEngine.objPaths.tools))
    bench.objEngine.settings.objScanner.blnClam = True
    bench.enable("virus_scanner")
    until(lambda: bench.objEngine.objTransfers.fncInspect is not None)
    return bench


def test_defenders_answer_is_understood():
    pthPlace = Path("C:/mods")
    strOutput = (
        "Scan starting...\n<===========================LIST OF DETECTED THREATS==========================>\n"
        "----------------------------- Threat information ------------------------------\n"
        "Threat                  : Virus:DOS/EICAR_Test_File\nResources               : 2 total\n"
        "    containerfile       : C:\\mods\\a.zip\n    file                : C:\\mods\\a.zip->eicar.txt\n"
        "    file                : C:\\mods\\b.txt\n"
    )
    assert defender.read(strOutput, pthPlace) == [
        Threat(Path("C:\\mods\\a.zip"), "Virus:DOS/EICAR_Test_File"),
        Threat(Path("C:\\mods\\b.txt"), "Virus:DOS/EICAR_Test_File"),
    ]
    assert defender.read("Scan finished.\nfound no threats.\n", pthPlace) == []


def test_clamavs_answer_is_understood():
    strOutput = "/a b/x: y.txt: Win.Test-1 FOUND\n/big.pak: Heuristics.Limits.Exceeded.MaxFileSize FOUND\n/c: OK\n"
    assert clamav.read(strOutput) == ([Threat(Path("/a b/x: y.txt"), "Win.Test-1")], [Path("/big.pak")])


def test_no_download_gets_past_a_warning(guarded, shop, tmp_path):
    objEngine = guarded.objEngine
    shop.bytData = b"GOOD" * 1000
    objGood = objEngine.objTransfers.add(Order("Good mod.zip", shop.address(), str(tmp_path / "good.zip")))
    until(lambda: objGood.objRecord.strStage == Stage.DONE)
    assert (tmp_path / "good.zip").is_file()

    shop.bytData, shop.strMark = BAD * 1000, '"two"'
    objEngine.objTransfers.add(Order("Bad mod.zip", shop.address(), str(tmp_path / "bad.zip")))
    until(lambda: "Bad mod.zip was quarantined" in guarded.titles() and objEngine.objTransfers.lstPast[-1].strProblem)
    assert not (tmp_path / "bad.zip").exists() and "quarantined" in objEngine.objTransfers.lstPast[-1].strProblem
    objScanner = objEngine.objFeatures.get("virus_scanner")
    assert [objLooked.blnHeld for objLooked in objScanner.lstLooked] == [False, True]

    # Letting it through puts it where it was going, and it is not asked about again.
    objHeld = objEngine.objHeld.lstItems[0]
    assert objHeld.lstSaid == [["ClamAV", "found", "Test.Bad"]]
    objScanner.let_through(objHeld)
    assert (tmp_path / "bad.zip").read_bytes() == BAD * 1000 and not objEngine.objHeld.lstItems
    objScanner.check_own(tmp_path / "bad.zip")


def test_own_mods_are_looked_at_too(guarded, tmp_path):
    pthMod = tmp_path / "Bad.pak"
    pthMod.write_bytes(BAD)
    with pytest.raises(HeldBack, match=r"was not added.*Test\.Bad"):
        guarded.objEngine.add_mod(pthMod)
    assert pthMod.is_file(), "A file of the user stays where it is"


def test_the_server_folder(guarded):
    objEngine = guarded.objEngine
    objScanner = objEngine.objFeatures.get("virus_scanner")
    pthBad = objEngine.objLayout.binaries / "extra.so"
    pthBad.write_bytes(BAD)
    objScanner.scan_server()
    until(lambda: objScanner.lstFindings and objScanner.objTask is None)
    assert pthBad.is_file(), "Nothing is moved without asking"
    assert "A virus scanner warns about the server folder" in guarded.titles()
    assert [objFinding.strPath for objFinding in objScanner.lstFindings] == [str(pthBad)]
    objScanner.hold(objScanner.lstFindings[0])
    assert not pthBad.exists() and not objScanner.lstFindings
    objEngine.objHeld.let_through(objEngine.objHeld.lstItems[0])
    assert pthBad.is_file()
    objScanner.scan_server()
    until(lambda: objScanner.objTask is None)
    assert objScanner.strLast.startswith("Nothing was found")


def test_switched_off_means_not_looked_at(guarded):
    guarded.objEngine.settings.dicFeatures["virus_scanner"] = False
    guarded.objEngine.save_settings()
    until(lambda: guarded.objEngine.objTransfers.fncInspect is None)
    assert guarded.objEngine.fncCheckOwn is None


@pytest.mark.parametrize(
    ("lstAnswers", "blnHoldUnsure", "blnHeld"),
    [
        ([Answer.CLEAN, Answer.FOUND], False, True),
        ([Answer.CLEAN, Answer.UNSURE], True, False),
        ([Answer.UNSURE], False, False),
        ([Answer.UNSURE, Answer.UNSURE], True, True),
        ([Answer.CLEAN], True, False),
    ],
)
def test_one_warning_is_enough(lstAnswers, blnHoldUnsure, blnHeld):
    from xkpal.core.parts.scanner import held_back

    assert held_back([Said("x", enmAnswer) for enmAnswer in lstAnswers], blnHoldUnsure) is blnHeld


def test_held_files_survive_a_restart(tmp_path):
    pthFile = tmp_path / "x.dll"
    pthFile.write_bytes(b"1")
    objHeld = HeldFiles(tmp_path / "held").add(pthFile, "x.dll", "example.com", [], strTarget=str(pthFile))
    objAgain = HeldFiles(tmp_path / "held")
    assert objAgain.lstItems == [objHeld] and not pthFile.exists()
    pthFile.write_bytes(b"other")
    with pytest.raises(FileExistsError):
        objAgain.let_through(objAgain.lstItems[0])
    assert pthFile.read_bytes() == b"other"
    objAgain.delete(objAgain.lstItems[0])
    assert not HeldFiles(tmp_path / "held").lstItems


def test_a_mac_without_ready_programs_gets_the_makers_package(monkeypatch, tmp_path):
    """Homebrew builds nothing for Intel Macs any more, so the app asks ClamAV's makers there."""
    monkeypatch.setattr(packages, "WINDOWS", False)
    monkeypatch.setattr(packages, "MAC", True)
    monkeypatch.setattr(packages.shutil, "which", lambda strName: "/usr/local/bin/brew" if strName == "brew" else None)
    monkeypatch.setattr(packages, "INTEL", False)
    assert packages.CLAMAV.command() == ("/usr/local/bin/brew", "install", "clamav")
    monkeypatch.setattr(packages, "INTEL", True)
    assert packages.CLAMAV.command() == () and packages.DOCKER.command()[-1] == "docker-desktop"
    monkeypatch.setattr(clamav, "MAC", True)
    assert ClamAv.from_makers() and ClamAv.can_install()

    # A name of a folder stays a name, whatever is in it.
    monkeypatch.setattr(macpackage.os, "geteuid", lambda: 501, raising=False)
    pthOdd = tmp_path / '"; rm -rf $HOME; "' / "clamav.pkg"
    lstQuiet, lstAsk = macpackage.commands(pthOdd, "ClamAV")
    assert lstQuiet[:3] == ["/usr/bin/sudo", "-n", "/usr/sbin/installer"] and str(pthOdd) in lstQuiet
    assert lstAsk[-2] == str(pthOdd) and not any(str(pthOdd) in strPart for strPart in lstAsk[:-2])


def test_virustotal_needs_a_key():
    with pytest.raises(ScannerError, match="key"):
        VirusTotal().look_up("0" * 64, "", 3, Task("test"))


@pytest.mark.skipif(not os.environ.get("XKPAL_REAL_SCANNERS"), reason="needs a real virus scanner")
def test_with_the_real_scanners(tmp_path):
    """Runs on GitHub's computers, with Defender on Windows and ClamAV everywhere."""
    objClam = ClamAv(tmp_path / "tools")
    if objClam.folder() is None:
        objClam.install(Task("ClamAV"))
    elif objClam.signs() is None:
        objClam.renew(Task("ClamAV"))
    assert objClam.problem() == ""
    pthGood, pthBad = tmp_path / "good file.zip", tmp_path / "bad file.zip"
    with zipfile.ZipFile(pthGood, "w") as filArchive:
        filArchive.writestr("readme.txt", "nothing special")
    with zipfile.ZipFile(pthBad, "w") as filArchive:
        filArchive.writestr("eicar.com", EICAR)
    lstWorked = []
    for objScanner in [objClam, *([Defender()] if sys.platform == "win32" else [])]:
        try:
            assert objScanner.scan([pthGood], Task("good")) == []
            lstFound = objScanner.scan([pthBad], Task("bad"))
        except ScannerError as excError:
            print(objScanner.strName, "could not look:", excError)
            continue
        print(objScanner.strName, lstFound)
        assert [objThreat.pthFile for objThreat in lstFound] == [pthBad] and "eicar" in lstFound[0].strName.lower()
        lstWorked.append(objScanner.strName)
    assert "ClamAV" in lstWorked
