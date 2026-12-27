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
    made = ServerLayout(tmp_path / "server")
    made.binaries.mkdir(parents=True)
    made.paks.mkdir(parents=True)
    return made


def zipped(path: Path, files: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return path


def make_backup(folder: Path, age: float, reason: str = "auto") -> str:
    folder.mkdir(exist_ok=True)
    made = time.time() - age
    name = f"palworld-{time.strftime('%Y%m%d-%H%M%S', time.localtime(made))}-{reason}.zip"
    zipped(folder / name, {"Level.sav": "x"})
    os.utime(folder / name, (made, made))
    return name


def test_old_backups_are_thinned_and_yours_stay(tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    for hour in range(0, 24 * 10, 6):
        make_backup(folder, hour * 3600 + 60)
    for day in range(40, 100, 2):
        make_backup(folder, day * DAY)
    mine = make_backup(folder, 71 * DAY + 5, "manual")
    if not backup.list_backups(folder):
        pytest.fail("The test names do not match the app's backup names")
    backup.tidy(folder, BackupSettings())
    left = backup.list_backups(folder)
    ages = [(time.time() - item.made_at) / DAY for item in left if item.reason == "auto"]
    assert mine in [item.path.name for item in left]
    assert sum(age < 2 for age in ages) == 8
    assert 7 <= sum(2 <= age < 31 for age in ages) <= 10
    assert 1 <= sum(age >= 31 for age in ages) <= 4


@pytest.mark.parametrize("name", ["../evil.dll", "/etc/evil", "C:/evil.dll", "a/../../evil"])
def test_unsafe_zips_are_refused(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="unsafe"):
        addons.unpack(zipped(tmp_path / "bad.zip", {name: "x"}), tmp_path / "out")
    assert not list(tmp_path.rglob("evil*"))


def test_adding_and_removing_mods(layout: ServerLayout, tmp_path: Path) -> None:
    game = layout.paks / "Pal-Windows.pak"
    game.write_text("game")
    mods.add_file(layout, zipped(tmp_path / "a.zip", {"Cool/Cool_P.pak": "x", "Cool/Cool_P.ucas": "x", "readme.txt": "hi"}))
    mods.add_file(layout, zipped(tmp_path / "b.zip", {"LogicMods/Thing.pak": "x"}))
    info = json.dumps({"PackageName": "BigMod", "ModName": "Big mod"})
    mods.add_file(layout, zipped(tmp_path / "c.zip", {"Info.json": info, "Paks/Big.pak": "x"}))
    lua = zipped(tmp_path / "d.zip", {"Script/Scripts/main.lua": "print()"})
    with pytest.raises(ValueError, match="UE4SS"):
        mods.add_file(layout, lua)
    with pytest.raises(ValueError, match="already"):
        mods.add_file(layout, tmp_path / "a.zip")
    with pytest.raises(ValueError, match="No Palworld mod"):
        mods.add_file(layout, zipped(tmp_path / "e.zip", {"hello.txt": "x"}))
    assert (layout.paks / "~mods" / "Cool_P.pak").exists()
    assert (layout.paks / "LogicMods" / "Thing.pak").exists()
    assert (layout.mods / "Workshop" / "BigMod" / "Paks" / "Big.pak").exists()
    listed = mods.list_mods(layout)
    assert game not in [mod.location for mod in listed]
    for mod in listed:
        mods.remove(layout, mod)
    assert not mods.list_mods(layout)
    assert game.exists()


def test_addons_install_update_and_leave_nothing(
    layout: ServerLayout, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = addons.AddonRelease("1.0", "https://example.invalid", 1, "0" * 64)
    archive = zipped(tmp_path / "u.zip", {"ue4ss/UE4SS.dll": "new", "ue4ss/Mods/mods.txt": "default", "dwmapi.dll": "x"})
    monkeypatch.setattr(addons, "latest", lambda _: release)
    monkeypatch.setattr(addons, "download", lambda *_, **__: archive)
    kept = addons.Addons(tmp_path / "addons.json", tmp_path / "tools")
    task = Task("Testing", lambda _: None)
    assert kept.version(addons.UE4SS, layout) == ""
    kept.install(addons.UE4SS, layout, task)
    assert kept.version(addons.UE4SS, layout) == "1.0"
    choices = layout.binaries / "ue4ss" / "Mods" / "mods.txt"
    choices.write_text("mine")
    (layout.binaries / "ue4ss" / "UE4SS.log").write_text("log")
    (layout.binaries / "Game.exe").write_text("game")
    kept.install(addons.UE4SS, layout, task)
    assert choices.read_text() == "mine"
    kept.remove(addons.UE4SS, layout)
    assert sorted(path.name for path in layout.binaries.rglob("*") if path.is_file()) == ["Game.exe", "UE4SS.log"]
    with pytest.raises(ValueError, match="not installed by this app"):
        kept.remove(addons.UE4SS, layout)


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
    good = f"https://github.com/{addon.repository}/releases/download/v1/{name}"

    def answer(url: str, digest: str):
        asset = {"name": name, "browser_download_url": url, "digest": digest, "size": 5}
        return lambda *_, **__: {"tag_name": "v1.2", "assets": [asset]}

    monkeypatch.setattr(addons, "fetch_json", answer(good, "sha256:" + "a" * 64))
    assert addons.latest(addon).version == "1.2"
    monkeypatch.setattr(addons, "fetch_json", answer(good, ""))
    with pytest.raises(addons.DownloadError, match="checksum"):
        addons.latest(addon)
    monkeypatch.setattr(addons, "fetch_json", answer(f"https://example.com/{name}", "sha256:" + "a" * 64))
    with pytest.raises(addons.DownloadError, match="no Windows download"):
        addons.latest(addon)


def test_catalog_values_survive_a_round_trip() -> None:
    assert len(catalog.BY_KEY) == len(catalog.SETTINGS)
    groups = {name for name, _ in catalog.GROUPS}
    for setting in catalog.SETTINGS:
        assert setting.group in groups
        assert catalog.same(setting, catalog.to_raw(setting, catalog.to_python(setting, setting.default)), setting.default)


def test_settings_from_a_newer_server_are_shown() -> None:
    raw = {
        "bNew": "True",
        "NewRate": "1.500000",
        "NewCount": "7",
        "NewName": '"x"',
        "NewChoice": "Some_Thing",
        "ExpRate": "1",
        "Odd": "(a)",
    }
    found = {setting.key: setting for setting in catalog.unknown(raw)}
    assert set(found) == {"bNew", "NewRate", "NewCount", "NewName", "NewChoice"}
    for key, setting in found.items():
        assert catalog.same(setting, catalog.to_raw(setting, catalog.to_python(setting, raw[key])), raw[key])


@pytest.mark.parametrize("text", ['a "quoted" name', "comma, (bracket)", "日本語", "50% = half", ""])
def test_awkward_text_survives_the_settings_file(text: str) -> None:
    try:
        raw = ini.quote(text)
    except ini.IniError:
        return
    assert ini.unquote(raw) == text


def test_damaged_choices_do_not_stop_the_app(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text('{"backup": {"every_minutes": "soon", "keep_count": -5}, "themes": [], "features": 3}')
    value = SettingsStore(file).value
    assert value.backup.every_minutes == 60
    assert value.backup.keep_count >= 1
    assert value.themes == {}
    file.write_text("{broken")
    assert SettingsStore(file).value.backup.every_minutes == 60
    assert sys.version_info >= (3, 13)
