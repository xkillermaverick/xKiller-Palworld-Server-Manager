"""Tests for the permissions of the server's files: what is found, what is changed, and what is put back."""

from __future__ import annotations

import os
import stat
import sys
import types
from collections.abc import Iterator
from pathlib import Path

import pytest

import standin
from xkpal.core import files, rights, rightsfix
from xkpal.core.engine import Engine
from xkpal.core.layout import ServerLayout
from xkpal.core.paths import AppPaths
from xkpal.core.rights import Finding, Places

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such permissions")


def mode(pthFile: Path) -> int:
    """The nine permission bits of a file."""
    return stat.S_IMODE(pthFile.stat().st_mode) & 0o777


class House:
    """A server folder and an app folder that other accounts can get to, as in /srv or /opt."""

    def __init__(self, pthTop: Path) -> None:
        """Lays everything out with good permissions."""
        self.pthTop = pthTop
        self.objLayout = ServerLayout(standin.build(pthTop / "server"), blnWindows=False)
        self.objLayout.binaries.mkdir(parents=True, exist_ok=True)
        self.objLayout.config.mkdir(parents=True, exist_ok=True)
        for pthFile in (self.objLayout.launcher, self.objLayout.console_binary):
            pthFile.touch()
        self.pthData = pthTop / "data"
        (self.pthData / "backups").mkdir(parents=True)
        self.pthProgram = pthTop / "program"
        self.pthProgram.mkdir()
        self.pthLauncher = self.pthProgram / ("Launcher.command" if sys.platform == "darwin" else "Launcher.sh")
        self.pthLauncher.touch()
        for pthFolder, _, lstFiles in os.walk(pthTop):
            Path(pthFolder).chmod(0o755)
            for strName in lstFiles:
                (Path(pthFolder) / strName).chmod(0o644)
        for pthFile in (self.objLayout.launcher, self.objLayout.console_binary, self.pthLauncher):
            pthFile.chmod(0o755)
        self.objLayout.saved.chmod(0o700)
        self.pthData.chmod(0o700)

    def places(self, strGroup: str = "") -> Places:
        """The folders to look at."""
        return Places(self.pthData, self.pthData / "backups", self.pthProgram, None, self.objLayout, strGroup)

    def found(self, strGroup: str = "") -> dict[str, Finding]:
        """What is wrong now, by its short name."""
        return {objItem.strId: objItem for objItem in rights.check(self.places(strGroup)) if objItem.strId != "root"}


@pytest.fixture
def house(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[House]:
    """A server folder with good permissions. The folders above it count as open."""
    # Pytest closes its own folder to others, which would make every file unreachable.
    fncReal = rights.look

    def look(pthFile: Path) -> os.stat_result | None:
        """Shows the folders above the test as open to everybody."""
        objState = fncReal(pthFile)
        if objState is not None and pthFile in objHouse.pthTop.parents:
            return os.stat_result((0o40755, *tuple(objState)[1:]))
        return objState

    objHouse = House(tmp_path / "top")
    objHouse.pthTop.chmod(0o755)
    monkeypatch.setattr(rights, "look", look)
    # A Mac's test account has "staff" as its group, which counts as everybody.
    monkeypatch.setattr(rights, "EVERYBODY", set())
    yield objHouse
    files.share_new_files(False)


@pytest.fixture
def care(house: House, monkeypatch: pytest.MonkeyPatch) -> rightsfix.FileCare:
    """The part that changes permissions, with a real engine around it."""
    objEngine = Engine(AppPaths(house.pthData))
    objEngine.settings.objServer.strFolder = str(house.objLayout.pthRoot)
    objEngine._bind_server()
    monkeypatch.setattr(rightsfix, "program_folder", lambda: house.pthProgram)
    return objEngine.objFiles


def test_a_good_folder_has_nothing_to_fix(house: House) -> None:
    """A normal install gives no false alarm."""
    assert house.found() == {}


def test_programs_that_may_not_run_are_fixed_and_put_back(house: House, care: rightsfix.FileCare) -> None:
    """The server copied from Windows can start again, and undo makes it as it was."""
    house.objLayout.launcher.chmod(0o644)
    house.objLayout.console_binary.chmod(0o600)
    objFound = house.found()["run"]
    assert objFound.strTitle == "2 programs may not run"
    assert care.fix([objFound]) == 2
    # Whoever could read the program may run it, and nobody else.
    assert mode(house.objLayout.launcher) == 0o755
    assert mode(house.objLayout.console_binary) == 0o700
    assert "run" not in house.found()
    assert care.last() == objFound.strTitle
    assert care.undo() == 2
    assert mode(house.objLayout.launcher) == 0o644
    assert mode(house.objLayout.console_binary) == 0o600
    assert care.last() == ""
    assert care.undo() == 0


def test_open_passwords_are_only_reported_when_someone_can_reach_them(house: House, care: rightsfix.FileCare) -> None:
    """A closed folder above the files is protection enough."""
    house.objLayout.saved.chmod(0o755)
    house.pthData.chmod(0o755)
    objFound = house.found()["private"]
    assert {objStep.pthFile for objStep in objFound.tupSteps} == {
        house.pthData,
        house.pthData / "backups",
        house.objLayout.saved,
    }
    house.objLayout.pthRoot.chmod(0o750)
    house.pthData.chmod(0o750)
    assert "private" not in house.found()
    house.objLayout.pthRoot.chmod(0o755)
    care.fix([house.found()["private"]])
    assert mode(house.objLayout.saved) == 0o750
    assert house.found() == {}


def test_a_group_with_everybody_in_it_counts_as_everybody(house: House, monkeypatch: pytest.MonkeyPatch) -> None:
    """On a Mac every account is in the group staff."""
    house.objLayout.saved.chmod(0o750)
    assert house.found() == {}
    monkeypatch.setattr(rights, "EVERYBODY", {rights.group_name(house.objLayout.saved.stat().st_gid)})
    (objStep,) = house.found()["private"].tupSteps
    assert objStep.intAfter == 0o700


def test_files_that_everybody_may_change_are_closed(house: House, care: rightsfix.FileCare) -> None:
    """After chmod 777 anybody could swap the server's program."""
    house.objLayout.console_binary.chmod(0o777)
    house.objLayout.pthRoot.chmod(0o777)
    objFound = house.found()["open"]
    assert objFound.strTitle == "Everybody may change 2 files"
    care.fix([objFound])
    assert mode(house.objLayout.console_binary) == 0o775
    assert "open" not in house.found()


def test_two_fixes_of_the_same_file_do_not_undo_each_other(house: House, care: rightsfix.FileCare) -> None:
    """Fix all works on the file as it is, not on how it was when the check ran."""
    house.objLayout.console_binary.chmod(0o666)
    dicFound = house.found()
    assert set(dicFound) == {"run", "open"}
    care.fix(list(dicFound.values()))
    assert mode(house.objLayout.console_binary) == 0o775
    care.undo()
    assert mode(house.objLayout.console_binary) == 0o666


def test_locked_files_are_found_but_settings_files_are_left_to_the_other_check(house: House) -> None:
    """The settings check already offers to unlock the settings."""
    pthSave = house.objLayout.worlds / "ABC" / "Level.sav"
    pthSave.parent.mkdir(parents=True)
    pthSave.touch()
    pthSave.chmod(0o444)
    house.objLayout.world_settings.touch()
    house.objLayout.world_settings.chmod(0o444)
    (objStep,) = house.found()["locked"].tupSteps
    assert (objStep.pthFile, objStep.intAfter) == (pthSave, 0o644)


def test_links_are_never_followed(house: House, care: rightsfix.FileCare) -> None:
    """A link inside the server folder must not open or close anything outside it."""
    pthOutside = house.pthTop / "outside"
    pthOutside.mkdir()
    (pthOutside / "secret").touch()
    (pthOutside / "secret").chmod(0o666)
    pthOutside.chmod(0o777)
    (house.objLayout.pthRoot / "link").symlink_to(pthOutside)
    assert house.found() == {}
    # Someone swaps a file for a link between the check and the fix.
    house.objLayout.console_binary.chmod(0o777)
    objFound = house.found()["open"]
    house.objLayout.console_binary.unlink()
    house.objLayout.console_binary.symlink_to(pthOutside / "secret")
    with pytest.raises(rightsfix.RightsError, match="could not be changed"):
        care.fix([objFound])
    assert mode(pthOutside / "secret") == 0o666


def test_undo_leaves_files_alone_that_changed_since(house: House, care: rightsfix.FileCare) -> None:
    """What somebody did by hand after the fix is not lost."""
    house.objLayout.launcher.chmod(0o644)
    care.fix([house.found()["run"]])
    house.objLayout.launcher.chmod(0o700)
    assert care.undo() == 0
    assert mode(house.objLayout.launcher) == 0o700


def test_files_of_somebody_else_need_an_administrator(
    house: House, care: rightsfix.FileCare, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One start with sudo leaves files that belong to root. The command names only folders of the server."""
    intReal = os.getuid()
    monkeypatch.setattr(os, "geteuid", lambda: intReal + 1)
    objFound = house.found()["owner"]
    assert "belong to" in objFound.strTitle
    assert objFound.fixable
    assert "locked" not in house.found()
    lstCommand = rightsfix.owner_command(objFound.tupForeign, house.places())
    assert lstCommand[:5] == ["chown", "-R", "-h", "-P", f"{intReal + 1}:{os.getegid()}"]
    assert lstCommand[5:] == ["--", str(house.objLayout.pthRoot), str(house.pthData)]
    # Without a window to ask in, the command is given to type.
    monkeypatch.setattr(rightsfix, "can_ask", lambda: False)
    with pytest.raises(rightsfix.RightsError, match="sudo chown"):
        care.fix([objFound])


def test_a_refused_administrator_password_changes_nothing(care: rightsfix.FileCare, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pressing cancel in the password window is not a crash."""
    monkeypatch.setattr(rightsfix, "can_ask", lambda: True)
    monkeypatch.setattr(rightsfix.shutil, "which", lambda _strName: "/bin/false")
    with pytest.raises(rightsfix.RightsError):
        care._take_over(["chown"])


def test_sharing_with_a_group_and_stopping(house: House, care: rightsfix.FileCare, monkeypatch: pytest.MonkeyPatch) -> None:
    """The group may use everything, also new files, until sharing ends."""
    strGroup = rights.group_name(os.getegid())
    monkeypatch.setattr(rights, "groups", lambda: [strGroup])
    objChange = care.sharing(strGroup)
    assert objChange is not None
    care.share(strGroup, objChange)
    assert mode(house.objLayout.saved) == 0o770
    assert house.objLayout.saved.stat().st_mode & stat.S_ISGID
    assert mode(house.objLayout.console_binary) == 0o775
    assert house.found(strGroup) == {}
    files.write_atomic(house.objLayout.world_settings, b"text")
    assert mode(house.objLayout.world_settings) == 0o660
    (house.objLayout.saved / "made-by-the-server").touch()
    assert mode(house.objLayout.saved / "made-by-the-server") == 0o660

    objChange = care.sharing("")
    assert objChange is not None
    care.share("", objChange)
    assert mode(house.objLayout.saved) == 0o700
    assert not house.objLayout.saved.stat().st_mode & stat.S_ISGID
    with pytest.raises(rightsfix.RightsError, match="not in the group"):
        care.share("wheel", None)


def test_a_server_loose_in_the_home_folder_is_not_touched(house: House, monkeypatch: pytest.MonkeyPatch) -> None:
    """Otherwise sharing the server would share everything a person has."""
    house.objLayout.console_binary.chmod(0o777)
    monkeypatch.setattr(Path, "home", lambda: house.objLayout.pthRoot)
    assert set(house.found()) == {"wide"}
    assert rights.share(house.objLayout, rights.group_name(os.getegid())) is None


def test_disks_that_cannot_hold_a_server(house: House, monkeypatch: pytest.MonkeyPatch) -> None:
    """A disk without programs or permissions is named, and useless fixes are not offered."""
    if not hasattr(os, "ST_NOEXEC"):
        pytest.skip("This system does not say it")

    objDisk = types.SimpleNamespace(f_flag=os.ST_NOEXEC | os.ST_RDONLY)
    monkeypatch.setattr(os, "statvfs", lambda _pthFolder: objDisk)
    assert {"noexec", "read-only"} <= set(house.found())
    monkeypatch.setattr(rights, "_disk_kind", lambda _pthFolder: "exfat")
    house.objLayout.console_binary.chmod(0o777)
    assert "open" not in house.found()
    assert "forgets" in house.found()


def test_a_cloud_folder_is_a_bad_place(house: House) -> None:
    """Company names behind the cloud's name do not hide it."""
    objLayout = ServerLayout(Path("/home/me/OneDrive - Contoso/server"), blnWindows=False)
    (objFound,) = rights._cloud(Places(house.pthData, house.pthData, house.pthProgram, None, objLayout))
    assert objFound.blnAdvice
    assert "OneDrive - Contoso" in objFound.strTitle


def test_changes_are_shown_in_words_and_all_of_them(house: House) -> None:
    """The same change of many files is one line, and says how many."""
    for intNumber in range(6):
        (house.objLayout.pthRoot / f"file{intNumber}").touch()
        (house.objLayout.pthRoot / f"file{intNumber}").chmod(0o666)
    house.objLayout.saved.chmod(0o755)
    dicFound = house.found()
    ((strName, strWords),) = rights.describe(dicFound["open"].tupSteps)
    assert strName.startswith("6 files: ")
    assert strName.endswith("and 4 more")
    assert strWords == "No longer allowed for everybody else: change it. (rw-rw-rw- to rw-rw-r--)"
    ((strName, strWords),) = rights.describe(dicFound["private"].tupSteps)
    assert (strName, strWords) == ("Saved", "No longer allowed for everybody else: look inside. (rwxr-xr-x to rwxr-x---)")
    # Two things wrong with one file are shown as the one change it gets.
    house.objLayout.console_binary.chmod(0o666)
    lstSteps = rights.together(house.found().values())
    (objStep,) = [objItem for objItem in lstSteps if objItem.pthFile == house.objLayout.console_binary]
    ((_, strWords),) = rights.describe([objStep])
    assert strWords == (
        "Now allowed for you, the group, everybody else: run it. "
        "No longer allowed for everybody else: change it. (rw-rw-rw- to rwxrwxr-x)"
    )


def test_new_files_are_closed_and_old_ones_keep_their_permissions(tmp_path: Path) -> None:
    """Saving a settings file must not open it to everybody again."""
    files.write_atomic(tmp_path / "new", b"1")
    assert mode(tmp_path / "new") == 0o600
    (tmp_path / "new").chmod(0o640)
    files.write_atomic(tmp_path / "new", b"2")
    assert mode(tmp_path / "new") == 0o640
    files.write_atomic(tmp_path / "new", b"3", blnPrivate=True)
    assert mode(tmp_path / "new") == 0o600
    assert mode(AppPaths(tmp_path / "data").ensure().pthRoot) == 0o700
