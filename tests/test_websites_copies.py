"""Backups of websites: what is in them, which ones stay, and that putting one back never leaves half a website."""

from __future__ import annotations

import os
import sys
import zipfile
from pathlib import Path

import pytest

from conftest import free_port, until
from xkpal.core.hosting.kit import KitError
from xkpal.core.settings import WebsiteSettings
from xkpal.core.tasks import Cancelled, Task
from xkpal.core.websites import copies


class PlayedDatabase:
    """A database that is only a text."""

    def __init__(self, strText: str = "") -> None:
        """Starts with something in it."""
        self.strText, self.blnRuns, self.blnRefuses = strText, True, False

    @property
    def running(self) -> bool:
        """Says if it runs."""
        return self.blnRuns

    def export(self, _strName: str, pthTarget: Path, _objTask: Task) -> None:
        """Writes it down."""
        pthTarget.write_text(self.strText, "utf-8")

    def load(self, _strName: str, _strPassword: str, pthSource: Path, _objTask: Task) -> None:
        """Reads it, unless it is told to fail."""
        if self.blnRefuses:
            raise KitError("The database refused.")
        self.strText = pthSource.read_text("utf-8")


@pytest.fixture
def objSite(tmp_path: Path) -> WebsiteSettings:
    """A small website with a hidden file, an empty folder and a name in another language."""
    pthFolder = tmp_path / "site"
    (pthFolder / "wp-content" / "uploads").mkdir(parents=True)
    (pthFolder / "cache").mkdir()
    (pthFolder / "index.php").write_text("first", "utf-8")
    (pthFolder / ".htaccess").write_text("rules", "utf-8")
    (pthFolder / "wp-content" / "uploads" / "Grüße 日本.jpg").write_bytes(os.urandom(3000))
    return WebsiteSettings("one", "Site", str(pthFolder), strDatabase="site")


def everything(pthFolder: Path) -> dict[str, bytes | None]:
    """Every file and folder with what is in it."""
    return {
        pthOne.relative_to(pthFolder).as_posix(): pthOne.read_bytes() if pthOne.is_file() else None
        for pthOne in pthFolder.rglob("*")
    }


def test_a_website_comes_back_as_it_was(objSite: WebsiteSettings, tmp_path: Path) -> None:
    """Changed files are as before, new ones are gone, and so is what came into the database."""
    pthSite, pthKept, objData = Path(objSite.strFolder), tmp_path / "kept", PlayedDatabase("orders: 1")
    dicBefore = everything(pthSite)
    objCopy = copies.make(objSite, objData, pthKept, Task("Saving"), copies.BY_HAND)
    assert objCopy is not None and [objCopy] == copies.all_in(pthKept)
    assert [pthOne.name for pthOne in pthKept.iterdir()] == [objCopy.pthFile.name], "nothing else is left"
    (pthSite / "index.php").write_text("hacked", "utf-8")
    (pthSite / "shell.php").write_text("bad", "utf-8")
    (pthSite / ".htaccess").unlink()
    (pthSite / "new" / "deep").mkdir(parents=True)
    objData.strText = "orders: gone"
    copies.put_back(objSite, "", objData, objCopy, pthKept, Task("Restoring"))
    assert everything(pthSite) == dicBefore
    assert objData.strText == "orders: 1"
    assert [pthOne.name for pthOne in pthKept.iterdir()] == [objCopy.pthFile.name]


def test_a_failed_restore_changes_nothing(objSite: WebsiteSettings, tmp_path: Path) -> None:
    """Whether the database refuses, somebody cancels, or a name in the file is bad: the website is as it was."""
    pthSite, pthKept, objData = Path(objSite.strFolder), tmp_path / "kept", PlayedDatabase("old")
    objCopy = copies.make(objSite, objData, pthKept, Task("Saving"))
    (pthSite / "index.php").write_text("second", "utf-8")
    (pthSite / "later.txt").write_text("later", "utf-8")
    objData.strText = "new"
    dicNow = everything(pthSite)

    objData.blnRefuses = True
    with pytest.raises(KitError, match="refused"):
        copies.put_back(objSite, "", objData, objCopy, pthKept, Task("Restoring"))
    assert (everything(pthSite), objData.strText) == (dicNow, "new")

    objData.blnRefuses = False
    objTask = Task("Restoring")
    objTask.cancel()
    with pytest.raises(Cancelled):
        copies.put_back(objSite, "", objData, objCopy, pthKept, objTask)
    assert (everything(pthSite), objData.strText) == (dicNow, "new")

    for strBad in ("files/../out.txt", "files//etc/out.txt", "files/C:/out.txt"):
        with zipfile.ZipFile(objCopy.pthFile, "a") as filArchive:
            filArchive.writestr(strBad, "x")
        with pytest.raises(KitError, match="unsafe"):
            copies.put_back(objSite, "", objData, objCopy, pthKept, Task("Restoring"))
        assert (everything(pthSite), objData.strText) == (dicNow, "new")
        assert not (tmp_path / "out.txt").exists()
        objCopy = copies.make(objSite, objData, pthKept, Task("Saving"), copies.BY_HAND)

    objCopy.pthFile.write_bytes(objCopy.pthFile.read_bytes()[:200])
    with pytest.raises(KitError):
        copies.put_back(objSite, "", objData, objCopy, pthKept, Task("Restoring"))
    assert everything(pthSite) == dicNow


def test_a_computer_that_went_off_meanwhile(objSite: WebsiteSettings) -> None:
    """The old files are still in a hidden folder. They come back at the next start."""
    pthSite = Path(objSite.strFolder)
    dicBefore = everything(pthSite)
    for strFolder in (".xk-old", ".xk-new"):
        (pthSite / strFolder).mkdir()
    (pthSite / "index.php").rename(pthSite / ".xk-old" / "index.php")
    (pthSite / "wp-content").rename(pthSite / ".xk-old" / "wp-content")
    (pthSite / "index.php").write_text("half", "utf-8")
    (pthSite / ".xk-new" / "rest.txt").write_text("rest", "utf-8")
    copies.recover(pthSite)
    assert everything(pthSite) == dicBefore
    copies.recover(pthSite)
    assert everything(pthSite) == dicBefore


def test_nothing_new_makes_no_backup(objSite: WebsiteSettings, tmp_path: Path) -> None:
    """The app's own ones are left out then. Somebody who presses the button gets one."""
    pthKept, objData = tmp_path / "kept", PlayedDatabase("a")

    def again(*, blnEvenSame: bool = False) -> bool:
        """Says if there is one more."""
        for objCopy in copies.all_in(pthKept):
            # Two in the same second would have the same name.
            objCopy.pthFile.replace(pthKept / "20250101-120000.zip")
        return copies.make(objSite, objData, pthKept, Task("Saving"), blnEvenSame=blnEvenSame) is not None

    assert again()
    assert not again()
    assert again(blnEvenSame=True)
    objData.strText = "b"
    assert again()
    (Path(objSite.strFolder) / "index.php").write_text("longer than it was", "utf-8")
    assert again()
    objData.blnRuns = False
    with pytest.raises(KitError, match="Turn the website on"):
        again()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows needs a permission for links")
def test_links_are_left_out_and_stay(objSite: WebsiteSettings, tmp_path: Path) -> None:
    """A link may lead to anything on this computer, so its target is never read or written."""
    pthSite, pthOutside, objData = Path(objSite.strFolder), tmp_path / "outside", PlayedDatabase()
    pthOutside.mkdir()
    (pthOutside / "private.txt").write_text("mine", "utf-8")
    (pthSite / "storage").symlink_to(pthOutside, target_is_directory=True)
    (pthSite / "wp-content" / "one.txt").symlink_to(pthOutside / "private.txt")
    objCopy = copies.make(objSite, objData, tmp_path / "kept", Task("Saving"))
    with zipfile.ZipFile(objCopy.pthFile) as filArchive:
        assert not [strName for strName in filArchive.namelist() if "storage" in strName or "one.txt" in strName]
    copies.put_back(objSite, "", objData, objCopy, tmp_path / "kept", Task("Restoring"))
    assert (pthSite / "storage").is_symlink() and (pthSite / "wp-content" / "one.txt").is_symlink()
    assert (pthOutside / "private.txt").read_text("utf-8") == "mine"


def test_old_ones_go_and_yours_stay(tmp_path: Path) -> None:
    """The last seven stay, then one a month for half a year. The ones by hand are never touched."""
    pthKept = tmp_path / "kept"
    pthKept.mkdir()
    for intDay in range(1, 29):
        (pthKept / f"202612{intDay:02}-040000.zip").write_bytes(b"x")
    for intMonth in range(1, 12):
        for intDay in (3, 9):
            (pthKept / f"2026{intMonth:02}{intDay:02}-040000.zip").write_bytes(b"x")
        (pthKept / f"2026{intMonth:02}05-040000-hand.zip").write_bytes(b"x")
        (pthKept / f"2026{intMonth:02}05-040000-before.zip").write_bytes(b"x")
    (pthKept / "notes.zip").write_bytes(b"x")
    copies.thin(pthKept)
    lstLeft = copies.all_in(pthKept)
    assert sum(objCopy.strWhy == copies.BY_HAND for objCopy in lstLeft) == 11
    assert [objCopy.pthFile.name[:8] for objCopy in lstLeft if objCopy.strWhy == copies.BEFORE] == ["20261105", "20261005"]
    lstOurs = [objCopy.pthFile.name[:8] for objCopy in lstLeft if not objCopy.strWhy]
    assert lstOurs[:7] == [f"202612{intDay}" for intDay in range(28, 21, -1)]
    assert lstOurs[7:] == ["20261221", "20261109", "20261009", "20260909", "20260809", "20260709"]
    assert (pthKept / "notes.zip").is_file()


def test_the_app_makes_them_by_itself(bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Once a day for each website that is on, in the folder for backups and in the second one. They move along too."""
    bench.enable("websites")
    until(lambda: bench.objEngine.objFeatures.get("websites"))
    objWork = bench.objEngine.objFeatures.get("websites")
    monkeypatch.setattr(objWork.objHouse, "bring", lambda _objAll: None)
    for strId, dicMore in (("on", {}), ("off", {"blnOn": False}), ("never", {"intCopyDays": 0}), ("gone", {})):
        pthFolder = tmp_path / strId
        if strId != "gone":
            pthFolder.mkdir()
            (pthFolder / "index.html").write_text(strId, "utf-8")
        objWork.options.lstSites.append(
            WebsiteSettings(strId, f"Site {strId}", str(pthFolder), intPort=free_port(), **dicMore)
        )
    objOn = objWork.options.lstSites[0]
    bench.objEngine.settings.objBackup.strCopyTo = str(tmp_path / "second")
    objWork._copy_due()
    objWork._copy_due()
    assert [len(copies.all_in(objWork.kept(objSite))) for objSite in objWork.options.lstSites] == [1, 0, 0, 0]
    assert len(copies.all_in(tmp_path / "second" / "websites" / "on")) == 1
    lstSaid = [objEvent for objEvent in bench.objEngine.objHistory.recent() if "was not backed up" in objEvent.strTitle]
    assert len(lstSaid) == 1 and "Site gone" in lstSaid[0].strTitle

    (tmp_path / "on" / "index.html").write_text("changed", "utf-8")
    objWork.put_back(objOn, copies.all_in(objWork.kept(objOn))[0], Task("Restoring"))
    assert (tmp_path / "on" / "index.html").read_text("utf-8") == "on"
    assert {objCopy.strWhy for objCopy in copies.all_in(objWork.kept(objOn))} == {"", copies.BEFORE}
    assert not objWork.objHouse.setHeld

    bench.objEngine.move_backups(tmp_path / "elsewhere").objFinished.wait(30)
    assert objWork.kept(objOn).is_relative_to(tmp_path / "elsewhere")
    assert len(copies.all_in(objWork.kept(objOn))) == 2
