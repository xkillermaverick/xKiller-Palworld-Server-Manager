"""Backups, mods, add-ons and settings files, without a server."""

from __future__ import annotations

import json
import os
import sys
import time
import zipfile
from pathlib import Path

import pytest

from xkpal.core import addons, backup, catalog, ini, mods
from xkpal.core.layout import ServerLayout
from xkpal.core.settings import BackupSettings, SettingsStore
from xkpal.core.tasks import Task

DAY = 86400


@pytest.fixture
def layout(tmp_path: Path) -> ServerLayout:
    """An empty server folder."""
    objMade = ServerLayout(tmp_path / "server")
    objMade.binaries.mkdir(parents=True)
    objMade.paks.mkdir(parents=True)
    return objMade


def zipped(pthLocation: Path, dicFiles: dict[str, str]) -> Path:
    """Makes a zip file."""
    with zipfile.ZipFile(pthLocation, "w") as filArchive:
        for strName, strText in dicFiles.items():
            filArchive.writestr(strName, strText)
    return pthLocation


def make_backup(pthFolder: Path, dblAge: float, strReason: str = "auto") -> str:
    """Makes a backup of a certain age and returns its name."""
    pthFolder.mkdir(exist_ok=True)
    dblMade = time.time() - dblAge
    strName = f"palworld-{time.strftime('%Y%m%d-%H%M%S', time.localtime(dblMade))}-{strReason}.zip"
    zipped(pthFolder / strName, {"Level.sav": "x"})
    os.utime(pthFolder / strName, (dblMade, dblMade))
    return strName


def test_old_backups_are_thinned_and_yours_stay(tmp_path: Path) -> None:
    pthFolder = tmp_path / "backups"
    for intHour in range(0, 24 * 10, 6):
        make_backup(pthFolder, intHour * 3600 + 60)
    for intDay in range(40, 100, 2):
        make_backup(pthFolder, intDay * DAY)
    strMine = make_backup(pthFolder, 71 * DAY + 5, "manual")
    if not backup.list_backups(pthFolder):
        pytest.fail("The test names do not match the app's backup names")
    backup.tidy(pthFolder, BackupSettings())
    lstLeft = backup.list_backups(pthFolder)
    lstAges = [(time.time() - objItem.dblMadeAt) / DAY for objItem in lstLeft if objItem.strReason == "auto"]
    assert strMine in [objItem.pthLocation.name for objItem in lstLeft]
    assert sum(dblAge < 2 for dblAge in lstAges) == 8
    assert 7 <= sum(2 <= dblAge < 31 for dblAge in lstAges) <= 10
    assert 1 <= sum(dblAge >= 31 for dblAge in lstAges) <= 4


@pytest.mark.parametrize("name", ["../evil.dll", "/etc/evil", "C:/evil.dll", "a/../../evil"])
def test_unsafe_zips_are_refused(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="unsafe"):
        addons.unpack(zipped(tmp_path / "bad.zip", {name: "x"}), tmp_path / "out")
    assert not list(tmp_path.rglob("evil*"))


def test_adding_and_removing_mods(layout: ServerLayout, tmp_path: Path) -> None:
    pthGame = layout.paks / "Pal-Windows.pak"
    pthGame.write_text("game")
    mods.add_file(layout, zipped(tmp_path / "a.zip", {"Cool/Cool_P.pak": "x", "Cool/Cool_P.ucas": "x", "readme.txt": "hi"}))
    mods.add_file(layout, zipped(tmp_path / "b.zip", {"LogicMods/Thing.pak": "x"}))
    strInfo = json.dumps({"PackageName": "BigMod", "ModName": "Big mod"})
    mods.add_file(layout, zipped(tmp_path / "c.zip", {"Info.json": strInfo, "Paks/Big.pak": "x"}))
    pthLua = zipped(tmp_path / "d.zip", {"Script/Scripts/main.lua": "print()"})
    with pytest.raises(ValueError, match="UE4SS"):
        mods.add_file(layout, pthLua)
    with pytest.raises(ValueError, match="already"):
        mods.add_file(layout, tmp_path / "a.zip")
    with pytest.raises(ValueError, match="No Palworld mod"):
        mods.add_file(layout, zipped(tmp_path / "e.zip", {"hello.txt": "x"}))
    assert (layout.paks / "~mods" / "Cool_P.pak").exists()
    assert (layout.paks / "LogicMods" / "Thing.pak").exists()
    assert (layout.mods / "Workshop" / "BigMod" / "Paks" / "Big.pak").exists()
    lstListed = mods.list_mods(layout)
    assert pthGame not in [objMod.pthLocation for objMod in lstListed]
    for objMod in lstListed:
        mods.remove(layout, objMod)
    assert not mods.list_mods(layout)
    assert pthGame.exists()


def test_addons_install_update_and_leave_nothing(
    layout: ServerLayout, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    objRelease = addons.AddonRelease("1.0", "https://example.invalid", 1, "0" * 64)
    pthArchive = zipped(tmp_path / "u.zip", {"ue4ss/UE4SS.dll": "new", "ue4ss/Mods/mods.txt": "default", "dwmapi.dll": "x"})
    monkeypatch.setattr(addons, "latest", lambda *_: objRelease)
    monkeypatch.setattr(addons, "download", lambda *_, **__: pthArchive)
    objKept = addons.Addons(tmp_path / "addons.json", tmp_path / "tools")
    objTask = Task("Testing", lambda _: None)
    assert objKept.version(addons.UE4SS, layout) == ""
    objKept.install(addons.UE4SS, layout, objTask)
    assert objKept.version(addons.UE4SS, layout) == "1.0"
    pthChoices = layout.binaries / "ue4ss" / "Mods" / "mods.txt"
    pthChoices.write_text("mine")
    (layout.binaries / "ue4ss" / "UE4SS.log").write_text("log")
    (layout.binaries / "Game.exe").write_text("game")
    # The new version has a file less and a file more. When the server does not run with it, all of that is undone.
    objKept.passed()
    pthNext = zipped(
        tmp_path / "v.zip", {"ue4ss/UE4SS.dll": "newer", "ue4ss/Mods/mods.txt": "default", "ue4ss/more.dll": "x"}
    )
    monkeypatch.setattr(addons, "latest", lambda *_: addons.AddonRelease("2.0", "https://example.invalid", 1, "0" * 64))
    monkeypatch.setattr(addons, "download", lambda *_, **__: pthNext)
    objKept.install(addons.UE4SS, layout, objTask)
    assert objKept.on_trial() == [addons.UE4SS]
    assert not (layout.binaries / "dwmapi.dll").exists()
    assert objKept.go_back(addons.UE4SS, layout) == "1.0"
    assert (layout.binaries / "ue4ss" / "UE4SS.dll").read_text() == "new"
    assert (layout.binaries / "dwmapi.dll").exists()
    assert not (layout.binaries / "ue4ss" / "more.dll").exists()
    assert objKept.failed_version(addons.UE4SS) == "2.0"
    assert objKept.on_trial() == []
    objKept.install(addons.UE4SS, layout, objTask)
    assert pthChoices.read_text() == "mine"
    objKept.remove(addons.UE4SS, layout)
    assert sorted(pthLocation.name for pthLocation in layout.binaries.rglob("*") if pthLocation.is_file()) == [
        "Game.exe",
        "UE4SS.log",
    ]
    with pytest.raises(ValueError, match="not installed by this app"):
        objKept.remove(addons.UE4SS, layout)


@pytest.mark.parametrize(
    ("addon", "name"),
    [
        (addons.PALDEFENDER, "PalDefender_Windows.zip"),
        (addons.UE4SS, "UE4SS-Palworld.zip"),
        (addons.SAVE_TOOLS, "PST_standalone_v2.4.6.zip"),
    ],
)
def test_only_checked_downloads_from_the_right_place(
    addon: addons.Addon, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    strGood = f"https://github.com/{addon.strRepository}/releases/download/v1/{name}"

    def answer(strUrl: str, strDigest: str):
        dicAsset = {"name": name, "browser_download_url": strUrl, "digest": strDigest, "size": 5}
        return lambda *_, **__: {"tag_name": "v1.2", "assets": [dicAsset]}

    monkeypatch.setattr(addons, "fetch_json", answer(strGood, "sha256:" + "a" * 64))
    assert addons.latest(addon, True).strVersion == "1.2"
    monkeypatch.setattr(addons, "fetch_json", answer(strGood, ""))
    with pytest.raises(addons.DownloadError, match="checksum"):
        addons.latest(addon, True)
    monkeypatch.setattr(addons, "fetch_json", answer(f"https://example.com/{name}", "sha256:" + "a" * 64))
    with pytest.raises(addons.DownloadError, match="no Windows download"):
        addons.latest(addon, True)
    with pytest.raises(addons.DownloadError, match="no Linux download"):
        addons.latest(addon, False)


def test_catalog_values_survive_a_round_trip() -> None:
    assert len(catalog.BY_KEY) == len(catalog.SETTINGS)
    setGroups = {strName for strName, _ in catalog.GROUPS}
    for objSetting in catalog.SETTINGS:
        assert objSetting.strGroup in setGroups
        assert catalog.same(
            objSetting,
            catalog.to_raw(objSetting, catalog.to_python(objSetting, objSetting.strDefault)),
            objSetting.strDefault,
        )


def test_settings_from_a_newer_server_are_shown() -> None:
    dicRaw = {
        "bNew": "True",
        "NewRate": "1.500000",
        "NewCount": "7",
        "NewName": '"x"',
        "NewChoice": "Some_Thing",
        "ExpRate": "1",
        "Odd": "(a)",
    }
    dicFound = {objSetting.strKey: objSetting for objSetting in catalog.unknown(dicRaw)}
    assert set(dicFound) == {"bNew", "NewRate", "NewCount", "NewName", "NewChoice"}
    for strKey, objSetting in dicFound.items():
        assert catalog.same(
            objSetting, catalog.to_raw(objSetting, catalog.to_python(objSetting, dicRaw[strKey])), dicRaw[strKey]
        )


@pytest.mark.parametrize("text", ['a "quoted" name', "comma, (bracket)", "日本語", "50% = half", ""])
def test_awkward_text_survives_the_settings_file(text: str) -> None:
    try:
        strRaw = ini.quote(text)
    except ini.IniError:
        return
    assert ini.unquote(strRaw) == text


def test_damaged_choices_do_not_stop_the_app(tmp_path: Path) -> None:
    pthFile = tmp_path / "settings.json"
    pthFile.write_text('{"backup": {"every_minutes": "soon", "keep_count": -5}, "themes": [], "features": 3}')
    objValue = SettingsStore(pthFile).objValue
    assert objValue.objBackup.intEveryMinutes == 60
    assert objValue.objBackup.intKeepCount >= 1
    assert objValue.dicThemes == {}
    pthFile.write_text("{broken")
    assert SettingsStore(pthFile).objValue.objBackup.intEveryMinutes == 60
    assert sys.version_info >= (3, 13)
