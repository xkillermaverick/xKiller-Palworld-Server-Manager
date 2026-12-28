"""Where the app is opened from. The same three places on every system: the menu, the desktop and the taskbar."""

from __future__ import annotations

import plistlib
import subprocess
import sys
from types import SimpleNamespace

import pytest

from xkpal.core import desktop
from xkpal.core.desktop import linux, mac
from xkpal.core.paths import AppPaths


@pytest.fixture
def home(monkeypatch, tmp_path):
    """A home folder of its own, so that the real one is never touched."""
    for strName in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(strName, str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    (tmp_path / "Desktop").mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / desktop.icon_file(AppPaths(tmp_path)).name).write_bytes(b"picture")
    return tmp_path


def test_every_system_has_the_same_places(home):
    objPaths, pthDesktop = AppPaths(home / "data", "Hard mode"), home / "Desktop"
    assert not desktop.in_menu("Hard mode")
    desktop.set_in_menu(True, objPaths)
    assert desktop.in_menu("Hard mode") and not desktop.in_menu("")
    desktop.set_on_desktop(True, pthDesktop, objPaths)
    desktop.set_on_desktop(True, pthDesktop, objPaths)
    assert desktop.on_desktop(pthDesktop, "Hard mode").exists()
    desktop.set_on_desktop(False, pthDesktop, objPaths)
    assert not list(pthDesktop.iterdir())
    desktop.set_in_menu(False, objPaths)
    desktop.set_in_menu(False, objPaths)
    assert not desktop.in_menu("Hard mode")
    assert isinstance(desktop.can_pin(), bool) and desktop.HOW and desktop.BY_HAND


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such programs")
def test_the_mac_app_is_whole(home):
    objPaths = AppPaths(home / "data")
    mac.set_in_menu(True, objPaths)
    pthApp = mac.menu_entry("")
    dicAbout = plistlib.loads((pthApp / "Contents" / "Info.plist").read_bytes())
    pthStart = pthApp / "Contents" / "MacOS" / dicAbout["CFBundleExecutable"]
    assert pthStart.stat().st_mode & 0o111 and "xkpal" in pthStart.read_text()
    subprocess.run(["/bin/sh", "-n", str(pthStart)], check=True)
    if sys.platform == "darwin":
        subprocess.run(["/usr/bin/plutil", "-lint", str(pthApp / "Contents" / "Info.plist")], check=True)
    mac.set_in_menu(False, objPaths)
    assert not pthApp.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="needs a shell script")
def test_favorites_of_linux(home, monkeypatch):
    # Stands in for the tool that reads and writes the desktop's choices.
    pthTool, pthList = home / "gsettings", home / "favorites"
    pthList.write_text("['firefox.desktop']")
    pthTool.write_text(f'#!/bin/sh\nif [ "$1" = set ]; then printf %s "$4" > "{pthList}"; else cat "{pthList}"; fi\n')
    pthTool.chmod(0o755)
    monkeypatch.setattr(linux.shutil, "which", lambda _strName: str(pthTool))
    objPaths = AppPaths(home / "data")
    assert linux.can_pin()
    assert linux.pin(objPaths)() is True
    linux.pin(objPaths)
    assert pthList.read_text() == f"['firefox.desktop', '{linux.DESKTOP_NAME}.desktop']"


def test_the_entry_of_the_linux_package_counts_too(home, monkeypatch):
    pthAll = home / "for-all.desktop"
    monkeypatch.setattr(linux, "_FOR_ALL", pthAll)
    assert not linux.in_menu("")
    pthAll.write_text("[Desktop Entry]\n")
    assert linux.in_menu("") and not linux.in_menu("Hard mode")
    # The user's own entry has the same name, so the desktop uses that one, also to hide the app.
    linux.set_in_menu(False, AppPaths(home / "data"))
    assert not linux.in_menu("")


def test_the_finished_mac_app_is_left_where_it_is(home, monkeypatch):
    pthApp = home / "Applications" / "Manager.app"
    (pthApp / "Contents" / "Resources").mkdir(parents=True)
    monkeypatch.setattr(mac, "finished_folder", lambda: pthApp / "Contents" / "Resources")
    monkeypatch.setattr(mac.Path, "home", lambda: home)
    objPaths = AppPaths(home / "data")
    assert mac.menu_entry("") == pthApp and mac.in_menu("")
    mac.set_in_menu(True, objPaths)
    with pytest.raises(OSError, match="out of the Applications folder"):
        mac.set_in_menu(False, objPaths)
    assert pthApp.is_dir()
    # An extra server still gets a small app of its own.
    assert mac.menu_entry("Hard mode") == home / "Applications" / mac.menu_entry("Hard mode").name


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
def test_the_shortcut_for_everybody_is_left_to_the_installer(home, monkeypatch):
    from xkpal.core.desktop import windows

    monkeypatch.setenv("PROGRAMDATA", str(home / "all"))
    pthAll = windows._for_all("")
    pthAll.parent.mkdir(parents=True)
    pthAll.touch()
    assert windows.in_menu("")
    with pytest.raises(OSError, match="everybody"):
        windows.set_in_menu(False, AppPaths(home / "data"))


@pytest.mark.parametrize(
    ("strAddress", "blnPage"),
    [
        ("https://www.nexusmods.com/palworld/mods/1?tab=files&file_id=5", True),
        ("http://127.0.0.1:8213/?enter=word", True),
        ("file:///C:/Windows/System32/calc.exe", False),
        ("ms-settings:privacy", False),
        ("steam://run/1623730", False),
        ("//server/share/tool.exe", False),
        ("https:///nowhere", False),
        ("", False),
    ],
)
def test_only_web_pages_are_opened(strAddress: str, blnPage: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    """The address on the page of a mod is written by a stranger, so it cannot start anything on this computer."""
    from xkpal.ui import links

    lstOpened: list[str] = []
    monkeypatch.setattr(links, "QDesktopServices", SimpleNamespace(openUrl=lambda objPage: not lstOpened.append(objPage)))
    assert links.go(strAddress) is blnPage
    assert len(lstOpened) == blnPage
