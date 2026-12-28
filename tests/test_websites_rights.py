"""Who may change the files of a website: what is found, what a repair does, and that it can go back."""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

import pytest

from xkpal.core.hosting.kit import Kit
from xkpal.core.hosting.makers import CADDY, CLOUDFLARED
from xkpal.core.layout import WINDOWS
from xkpal.core.websites.rights import Repair, Wrong, crowds_that_write, find, walk

objNumbers = pytest.mark.skipif(WINDOWS, reason="Windows has lists instead of numbers.")
objLists = pytest.mark.skipif(not WINDOWS, reason="Only Windows has lists.")


def _mode(pthOne: Path) -> int:
    """The rights of a file as a number."""
    return pthOne.stat().st_mode & 0o777


@pytest.fixture
def site(tmp_path: Path) -> Path:
    """A small website whose rights are as they should be."""
    pthFolder = tmp_path / "site"
    (pthFolder / "wp-content" / "uploads").mkdir(parents=True)
    for strName in ("index.php", "wp-config.php", "wp-content/uploads/cat.jpg"):
        (pthFolder / strName).write_text("x", "utf-8")
    if not WINDOWS:
        for pthOne in (pthFolder, *walk(pthFolder)):
            pthOne.chmod(0o755 if pthOne.is_dir() else 0o644)
        (pthFolder / "wp-config.php").chmod(0o600)
    return pthFolder


@objNumbers
def test_a_good_website_has_nothing_to_repair(site: Path, tmp_path: Path) -> None:
    """Nothing is told and nothing is written down when all is well, and stricter rights stay."""
    (site / "index.php").chmod(0o600)
    (site / "wp-content").chmod(0o700)
    assert find(site) == []
    objRepair = Repair(tmp_path / "own")
    assert objRepair.do(site, []) == 0
    assert objRepair.past == []


@objNumbers
def test_what_is_open_is_found_repaired_and_undone(site: Path, tmp_path: Path) -> None:
    """Each kind is told by its name, and going back gives exactly what was there."""
    dicBefore = {"wp-content/uploads": 0o777, "index.php": 0o666, "wp-config.php": 0o644, "wp-content/uploads/cat.jpg": 0}
    for strName, intMode in dicBefore.items():
        (site / strName).chmod(intMode)
    lstWrong = find(site)
    assert {objOne.strPath: objOne.strWhat for objOne in lstWrong} == {
        "wp-content/uploads": "everybody",
        "index.php": "everybody",
        "wp-config.php": "read",
        "wp-content/uploads/cat.jpg": "cannot",
    }
    objRepair = Repair(tmp_path / "own")
    assert objRepair.do(site, lstWrong) == 4
    assert find(site) == []
    assert _mode(site / "wp-config.php") == 0o600
    assert objRepair.undo() == 4
    assert {strName: _mode(site / strName) for strName in dicBefore} == dicBefore
    assert objRepair.undo() == 0


@objNumbers
def test_two_repairs_right_after_each_other(site: Path, tmp_path: Path) -> None:
    """Both can be undone, the newest first, and only the last ones are kept."""
    objRepair = Repair(tmp_path / "own")
    for strName in ("index.php", "wp-content/uploads/cat.jpg"):
        (site / strName).chmod(0o666)
        objRepair.do(site, find(site))
    assert len(objRepair.past) == 2
    objRepair.undo()
    assert (_mode(site / "index.php"), _mode(site / "wp-content/uploads/cat.jpg")) == (0o644, 0o666)
    objRepair.undo()
    assert _mode(site / "index.php") == 0o666
    for _intTime in range(8):
        (site / "index.php").chmod(0o666)
        objRepair.do(site, find(site))
    assert len(objRepair.past) == 5


@objNumbers
def test_links_are_told_and_never_followed(site: Path, tmp_path: Path) -> None:
    """A link out of the website is told. The file behind it keeps its rights."""
    pthOther = tmp_path / "other"
    pthOther.mkdir()
    pthSecret = pthOther / "secret.txt"
    pthSecret.write_text("x", "utf-8")
    pthSecret.chmod(0o666)
    (site / "out").symlink_to(pthOther)
    (site / "inside").symlink_to(site / "index.php")
    lstWrong = find(site)
    assert lstWrong == [Wrong("out", "leads")]
    assert Repair(tmp_path / "own").do(site, [*lstWrong, Wrong("out", "everybody", 0o777, 0o755)]) == 0
    assert _mode(pthSecret) == 0o666


def test_reading_the_lists_of_windows() -> None:
    """Whoever may only read is fine, and what a folder only hands on does not count for itself."""
    assert crowds_that_write("D:AI(A;ID;FA;;;SY)(A;ID;FA;;;BA)(A;ID;0x1200a9;;;BU)") == []
    assert crowds_that_write("D:(A;OICI;FA;;;WD)") == [("WD", True)]
    assert crowds_that_write("D:AI(A;OICIID;0x1301bf;;;AU)") == [("AU", False)]
    assert crowds_that_write("D:AI(A;OICIIOID;SDGXGWGR;;;AU)") == []
    assert crowds_that_write("D:(D;;FA;;;WD)") == []
    assert crowds_that_write("") == []


@objLists
def test_on_windows(site: Path, tmp_path: Path) -> None:
    """What everybody may change is found, repaired and undone, and this user can still write."""
    subprocess.run(["icacls", str(site), "/grant", "*S-1-1-0:(OI)(CI)F", "/Q"], check=True, capture_output=True)
    lstWrong = find(site)
    assert [objOne.strPath for objOne in lstWrong] == ["."]
    objRepair = Repair(tmp_path / "own")
    assert objRepair.do(site, lstWrong) == 1
    assert find(site) == []
    (site / "new.txt").write_text("x", "utf-8")
    assert (site / "index.php").read_text("utf-8") == "x"
    assert objRepair.undo() == 1
    assert [objOne.strPath for objOne in find(site)] == ["."]


def test_two_kits_share_one_list(tmp_path: Path) -> None:
    """The control panel and the websites write at the same time, and neither loses what the other wrote."""
    lstKits = [Kit(tmp_path / "web"), Kit(tmp_path / "web")]

    def write(objKit: Kit, objProgram: object) -> None:
        """Writes many times, like an update of everything."""
        for intTime in range(60):
            objKit._keep(objProgram, {"version": str(intTime)})

    lstThreads = [
        threading.Thread(target=write, args=tupWith) for tupWith in zip(lstKits, (CADDY, CLOUDFLARED), strict=True)
    ]
    for objOne in lstThreads:
        objOne.start()
    for objOne in lstThreads:
        objOne.join()
    assert [lstKits[0]._row(objOne)["version"] for objOne in (CADDY, CLOUDFLARED)] == ["59", "59"]
