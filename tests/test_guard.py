"""Checks that the app and PalDefender get along."""

from __future__ import annotations

import base64
import contextlib
import json
import os
import re
from pathlib import Path

import pytest

from conftest import Bench, free_port, until
from test_engine import idle, said
from xkpal.core import addons, catalog, duties, giving, guard, guardlist, rcon
from xkpal.core.engine import State
from xkpal.core.layout import ServerLayout
from xkpal.core.settings import AppSettings


@pytest.fixture
def objGuard(tmp_path: Path) -> guard.Guard:
    """PalDefender in an empty server folder."""
    return guard.Guard(ServerLayout(tmp_path / "server", blnWindows=False), tmp_path / "waiting.json")


def test_every_setting_is_described_once() -> None:
    assert len(guardlist.BY_KEY) == len(guardlist.SETTINGS)
    setGroups = {strGroup for strGroup, _ in guardlist.GROUPS}
    for objSetting in guardlist.SETTINGS:
        assert objSetting.strGroup in setGroups, objSetting.strKey
        varValue = catalog.to_python(objSetting, objSetting.strDefault)
        assert catalog.same(objSetting, catalog.to_raw(objSetting, varValue), objSetting.strDefault), objSetting.strKey


def test_changes_keep_everything_else(objGuard: guard.Guard) -> None:
    dicFile = {"MOTD": ["Hi"], "version": "1", "future": {"deep": [1, {"a": 2}]}, "PalWebhooks": {"webhookURL_Chat": "x"}}
    objGuard.config.parent.mkdir(parents=True)
    objGuard.config.write_text(json.dumps(dicFile))
    objGuard.write(
        {"useWhitelist": "True", "PalWebhooks.webhookURL_Deaths": '"https://y"', "antiVacuumMaxPickupDistance": "50"}
    )
    dicAfter = json.loads(objGuard.config.read_text())
    assert dicAfter["future"] == dicFile["future"]
    assert dicAfter["PalWebhooks"] == {"webhookURL_Chat": "x", "webhookURL_Deaths": "https://y"}
    assert dicAfter["useWhitelist"] is True
    assert dicAfter["antiVacuumMaxPickupDistance"] == 50.0
    assert json.loads(objGuard.config.with_name("Config.json.previous").read_text()) == dicFile


def test_a_damaged_file_is_understood_and_repaired(objGuard: guard.Guard) -> None:
    objGuard.config.parent.mkdir(parents=True)
    objGuard.config.write_text('{"MOTD": ["a, ] // b",], // mine\n "chatMessageMaxLen": 50,}')
    assert objGuard.damaged()
    assert objGuard.value("chatMessageMaxLen") == 50
    objGuard.write({"useWhitelist": "True"})
    assert not objGuard.damaged()
    assert json.loads(objGuard.config.read_text()) == {
        "MOTD": ["a, ] // b"],
        "chatMessageMaxLen": 50,
        "useWhitelist": True,
    }
    objGuard.config.write_text("{{{")
    with pytest.raises(guard.GuardError, match="damaged"):
        objGuard.raw()
    assert objGuard.value("chatMessageMaxLen") == 128


def test_new_settings_are_shown(objGuard: guard.Guard) -> None:
    objGuard.config.parent.mkdir(parents=True)
    objGuard.config.write_text(json.dumps({"newOne": 5, "newWords": "x", "logNetworking": True, "chatMessageMaxLen": "odd"}))
    dicFound = {objSetting.strKey: objSetting for objSetting in objGuard.settings()}
    assert dicFound["newOne"].enmType is catalog.Type.INT
    assert objGuard.raw()["newWords"] == '"x"'
    assert "logNetworking" not in dicFound
    # A value of the wrong kind shows the default instead of breaking the page.
    assert objGuard.value("chatMessageMaxLen") == 128


def test_a_folder_that_linux_cannot_load_from(tmp_path: Path) -> None:
    objSpaced = guard.Guard(ServerLayout(tmp_path / "my server", blnWindows=False), tmp_path / "waiting.json")
    assert objSpaced.environment() == {}
    objSpaced.program.parent.mkdir(parents=True)
    objSpaced.program.touch()
    with pytest.raises(guard.GuardError, match="space"):
        objSpaced.environment()


def test_the_key_is_private_and_narrow(objGuard: guard.Guard) -> None:
    objGuard.line_config.parent.mkdir(parents=True)
    objGuard.line_config.write_text(json.dumps({"Enabled": False, "Port": 4000, "Other": 1}))
    objGuard.open_line()
    assert json.loads(objGuard.line_config.read_text()) == {"Enabled": True, "Port": 4000, "Other": 1}
    dicToken = json.loads(objGuard.token_file.read_text())
    assert len(dicToken["Token"]) == 64
    assert "REST.*" not in dicToken["Permissions"]
    # Windows has no such marks on a file. There, the server's folder decides who may read it.
    assert os.name == "nt" or objGuard.token_file.stat().st_mode & 0o077 == 0
    objGuard.open_line()
    assert json.loads(objGuard.token_file.read_text()) == dicToken


def test_a_whole_day_with_paldefender(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    objEngine = bench.objEngine
    objGuard = objEngine.objGuard
    monkeypatch.setattr(guard, "PORT", free_port())
    monkeypatch.setattr(addons, "latest", lambda *_: addons.AddonRelease("9.9", "https://example.invalid", 1, "0" * 64))
    idle(bench, objEngine.start_server())

    def fetched(_strUrl: str, pthFile: Path, *_tupMore: object, **_dicMore: object) -> Path:
        """Stands in for the download. The server must still be running now."""
        import zipfile

        assert objEngine.objProcess.find() is not None
        with zipfile.ZipFile(pthFile, "w") as filZip:
            filZip.writestr("PalDefender.so", "not a real library")
        return pthFile

    monkeypatch.setattr(addons, "download", fetched)
    objGuard.open_line()
    intFirst = objEngine.objProcess.find().pid
    idle(bench, objEngine.install_addon(addons.PALDEFENDER))
    assert objGuard.installed
    assert objEngine.objProcess.find().pid != intFirst
    pthLog = objEngine.objProcess.pthLogFile
    assert re.search("PalDefender Anti Cheat v9.9 loaded", pthLog.read_text())
    # Changes work at once while the server runs, and settings the app does not know stay.
    assert objEngine.change_guard_settings({"MOTD": '["Hi there"]'})
    assert 'guard ["Hi there"]' in said(bench)
    assert objGuard.file()["somethingNew"] == 3
    objGuard.client().whisper("steam_1", "Only for you")
    assert '"UserID": "steam_1", "Message": "Only for you"' in said(bench)
    giving.give(objEngine, [("steam_1", "Ana")], giving.Gift({"Wood": 2}, [("Anubis", 3)], 7))
    assert 'guard give/items/steam_1 {"Items": [{"ItemID": "Wood", "Count": 2}]}' in said(bench)
    assert 'guard give/pals/steam_1 {"Pals": [{"PalID": "Anubis", "Level": 3}]}' in said(bench)
    assert 'guard give/progression/steam_1 {"EXP": 7}' in said(bench)
    # Without its line they wait until the server stops.
    objGuard.close_line()
    assert not objEngine.change_guard_settings({"MOTD": '["Later"]'})
    assert objGuard.value("MOTD") == ["Hi there"]
    idle(bench, objEngine.stop_server())
    assert objGuard.value("MOTD") == ["Later"]
    idle(bench, objEngine.remove_addon(addons.PALDEFENDER))
    assert not objGuard.installed
    assert objGuard.config.is_file()


def put_in(objGuard: guard.Guard, **dicSettings: object) -> None:
    """PalDefender as if it was installed, with these settings."""
    objGuard.folder.mkdir(parents=True, exist_ok=True)
    objGuard.program.touch()
    objGuard.config.write_text(json.dumps(dicSettings))


def test_nothing_is_done_twice(objGuard: guard.Guard) -> None:
    objSettings = AppSettings()
    objSettings.dicFeatures.update({"messages": True, "guests": True})
    objSettings.objGuests.dicAllowed["steam_1"] = "Annie"
    put_in(objGuard, MOTD=[], useAdminWhitelist=False)
    dicFound = {objDuty.strId: objDuty for objDuty in duties.find(objGuard, objSettings)}
    assert dicFound["greeting"].strWho == dicFound["guests"].strWho == duties.APP
    # Taking the offer moves the job to PalDefender, with the greeting written its own way.
    objGuard.write({**dicFound["greeting"].dicChanges, **dicFound["guests"].dicChanges})
    objGuard.set_guests(objSettings.objGuests.dicAllowed)
    assert objGuard.value("MOTD") == ["Welcome, {PlayerName}."]
    dicFound = {objDuty.strId: objDuty for objDuty in duties.find(objGuard, objSettings)}
    assert dicFound["greeting"].strWho == dicFound["guests"].strWho == duties.GUARD
    assert not any(objDuty.blnWarning for objDuty in dicFound.values())


def test_people_who_would_be_locked_out_are_pointed_out(objGuard: guard.Guard) -> None:
    put_in(objGuard, useAdminWhitelist=True, adminIPs=["127.0.0.1"], useWhitelist=True)
    lstFound = duties.find(objGuard, AppSettings())
    assert [objDuty.strId for objDuty in lstFound if objDuty.blnWarning] == ["admins", "guests"]
    objGuard.write(lstFound[0].dicChanges)
    objGuard.write(lstFound[1].dicChanges)
    assert not any(objDuty.blnWarning for objDuty in duties.find(objGuard, AppSettings()))


def test_both_lists_of_guests_stay_the_same(bench: Bench) -> None:
    objEngine, objGuard = bench.objEngine, bench.objEngine.objGuard
    put_in(objGuard, useWhitelist=False)
    objEngine.invite("steam_1", "Annie")
    assert objGuard.guests() == []
    # PalDefender starts to check, so its list gets everyone, and the app learns whom it did not know.
    objGuard.set_guests(["steam_2", "10.0.0.*"])
    objEngine.change_guard_settings({"useWhitelist": "True"})
    assert set(objGuard.guests()) == set(objEngine.settings.objGuests.dicAllowed) == {"steam_1", "steam_2", "10.0.0.*"}
    objEngine.uninvite("steam_2")
    assert set(objGuard.guests()) == set(objEngine.settings.objGuests.dicAllowed) == {"steam_1", "10.0.0.*"}


def test_settings_that_paldefender_resets_are_put_back(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    objEngine, objGuard = bench.objEngine, bench.objEngine.objGuard
    monkeypatch.setattr(guard, "PORT", free_port())
    objGuard.program.write_text("not a real library")
    objGuard.open_line()
    # Chosen before the first start, so the file does not say which version it is for.
    objEngine.change_guard_settings({"MOTD": '["Mine"]', "chatMessageMaxLen": "99"})
    idle(bench, objEngine.start_server())
    until(lambda: 'guard ["Mine"]' in said(bench))
    assert objGuard.value("MOTD") == ["Mine"]
    assert objGuard.value("chatMessageMaxLen") == 99
    until(lambda: any("restored" in strTitle for strTitle in bench.titles()))
    # The second start has nothing to restore.
    intNotes = sum("restored" in strTitle for strTitle in bench.titles())
    idle(bench, objEngine.restart_server())
    bench.ready()
    assert sum("restored" in strTitle for strTitle in bench.titles()) == intNotes


def test_a_choice_made_during_the_start_wins(objGuard: guard.Guard) -> None:
    put_in(objGuard, MOTD=["Old"], chatMessageMaxLen=50)
    objGuard.remember()
    objGuard.write({"chatMessageMaxLen": "60"})
    # PalDefender resets both.
    objGuard.config.write_text('{"version": "2", "MOTD": ["Hello"], "chatMessageMaxLen": 128}')
    assert len(objGuard.put_back()) == 2
    assert (objGuard.value("MOTD"), objGuard.value("chatMessageMaxLen")) == (["Old"], 60)
    assert objGuard.put_back() == []


def test_a_refusal_does_not_start_the_server_for_ever(bench: Bench) -> None:
    objEngine, objGuard = bench.objEngine, bench.objEngine.objGuard
    bench.enable("crash_restart")
    put_in(objGuard)
    (objGuard.folder / "refuse").touch()
    idle(bench, objEngine.start_server())
    until(lambda: objEngine.objSnapshot.enmState is State.STOPPED)
    assert objEngine.guard_refused()
    assert "PalDefender could not start" in bench.titles()
    idle(bench, objEngine.start_without_guard())
    assert objEngine.objProcess.find() is not None
    assert objEngine.guard_on_duty() is None


def test_commands_in_base64(monkeypatch: pytest.MonkeyPatch) -> None:
    lstSent = []
    lstAnswers = [(1, 2, ""), (2, 0, base64.b64encode("Grüße".encode()).decode()), (2, 0, "")]

    class Link:
        """A connection that remembers what was sent."""

        def sendall(self, bytData: bytes) -> None:
            """Keeps the message."""
            lstSent.append(bytData)

        def settimeout(self, _dblSeconds: float) -> None:
            """Does nothing."""

    monkeypatch.setattr(rcon.socket, "create_connection", lambda *_, **__: contextlib.nullcontext(Link()))
    monkeypatch.setattr(rcon, "_read", lambda _: lstAnswers.pop(0))
    assert rcon.run(1, "secret", "Broadcast Grüße", blnBase64=True) == "Grüße"
    assert base64.b64encode("Broadcast Grüße".encode()) in lstSent[1]


def test_an_update_the_server_does_not_run_with_is_undone(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    objEngine = bench.objEngine
    lstFiles = [{"PalDefender.so": "good"}]
    lstVersions = ["1.0"]
    monkeypatch.setattr(guard, "PORT", free_port())
    monkeypatch.setattr(
        addons, "latest", lambda *_: addons.AddonRelease(lstVersions[-1], "https://example.invalid", 1, "0" * 64)
    )

    def fetched(_strUrl: str, pthFile: Path, *_tupMore: object, **_dicMore: object) -> Path:
        """Stands in for the download."""
        import zipfile

        with zipfile.ZipFile(pthFile, "w") as filZip:
            for strName, strData in lstFiles[-1].items():
                filZip.writestr(strName, strData)
        return pthFile

    monkeypatch.setattr(addons, "download", fetched)
    idle(bench, objEngine.install_addon(addons.PALDEFENDER))
    assert objEngine.objAddons.on_trial() == [addons.PALDEFENDER]
    # A server that answers and is stopped by a person ran with it, however short that was.
    bench.up()
    idle(bench, objEngine.stop_server())
    assert objEngine.objAddons.on_trial() == []
    bench.enable("addon_updates")
    until(lambda: objEngine.objFeatures.get("addon_updates") is not None)
    objUpdates = objEngine.objFeatures.get("addon_updates")
    # The stand-in closes itself when it finds a file with this name, like PalDefender does after a new Palworld.
    lstVersions.append("2.0")
    lstFiles.append({"PalDefender.so": "bad", "PalDefender/refuse": ""})
    objUpdates.check()
    assert objUpdates.newer() == [(addons.PALDEFENDER, "2.0")]
    bench.up()
    objEngine.install_addon(addons.PALDEFENDER)
    until(lambda: objEngine.objAddons.failed_version(addons.PALDEFENDER) == "2.0", 40)
    bench.ready()
    assert objEngine.objAddons.version(addons.PALDEFENDER, objEngine.objLayout) == "1.0"
    assert (objEngine.objLayout.binaries / "PalDefender.so").read_text() == "good"
    assert "The server did not run with a new add-on" in bench.titles()
    # It is not offered again, until there is a version after it.
    assert objUpdates.newer() == []
    lstVersions.append("2.1")
    objUpdates.check()
    assert objUpdates.newer() == [(addons.PALDEFENDER, "2.1")]
