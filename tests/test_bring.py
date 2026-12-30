"""Settings from elsewhere: an old file, AMP's own file, a preset or the rules of a co-op world."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from xkpal.core import presets
from xkpal.core.files import write_json

OLD = """[/Script/Pal.PalGameWorldSettings]
OptionSettings=(Difficulty=None,ExpRate=3.000000,exprate2=1,bUseDefenseOtherGuildPlayer=True,DeathPenalty=Everything,\
DayTimeSpeedRate=2.000000,bIsUseCloudThing=True,ServerName="My old server",AdminPassword="hidden",PublicPort=8300,\
ServerPlayerMaxNum=20)
"""


def test_an_old_file_is_updated(tmp_path: Path) -> None:
    """Old names become new ones, values the game does not take stay out, and everything left out is named."""
    (tmp_path / "PalWorldSettings.ini").write_text(OLD, "utf-8")
    objFound = presets.bring(tmp_path / "PalWorldSettings.ini")
    assert objFound.dicValues["ExpRate"] == "3.000000"
    assert objFound.dicValues["bEnableDefenseOtherGuildPlayer"] == "True"
    assert objFound.dicValues["ServerPlayerMaxNum"] == "20"
    assert objFound.dicRenamed == {"bUseDefenseOtherGuildPlayer": "bEnableDefenseOtherGuildPlayer"}
    assert "bIsUseCloudThing" in objFound.lstGone and "bEnableDefenseOtherGuildPlayer" not in objFound.lstGone
    assert objFound.lstWrong == ["DeathPenalty"] and "DeathPenalty" not in objFound.dicValues
    assert objFound.dicPersonal == {"ServerName": '"My old server"', "AdminPassword": '"hidden"', "PublicPort": "8300"}
    assert presets.import_file(tmp_path / "PalWorldSettings.ini") == objFound.dicValues, "a preset never has them"


def test_the_file_of_amp(tmp_path: Path) -> None:
    """AMP keeps every setting under its name in one line, the player limit in another, and its own words are no values."""
    dicAmp = {
        "ExpRate": "2",
        "bIsPvP": "True",
        "ServerName": "AMP Palworld",
        "PublicPort": "{{$GamePort}}",
        "MultiThread": "x",
    }
    strText = (
        f"App.DisplayName=Palworld\nApp.MaxUsers=24\nApp.AppSettings={json.dumps(dicAmp)}\nApp.RemoteAdminPassword=secret\n"
    )
    (tmp_path / "GenericModule.kvp").write_text(strText, "utf-8")
    objFound = presets.bring(tmp_path / "GenericModule.kvp")
    assert objFound.dicValues == {"ExpRate": "2.000000", "bIsPvP": "True", "ServerPlayerMaxNum": "24"}
    assert objFound.dicPersonal == {"ServerName": '"AMP Palworld"', "AdminPassword": '"secret"'}
    assert objFound.lstGone == [], "what belongs to AMP is no setting of the game"
    (tmp_path / "GenericModule.kvp").write_text("App.DisplayName=Rust\nApp.AppSettings={\n", "utf-8")
    with pytest.raises(ValueError, match="No Palworld settings"):
        presets.bring(tmp_path / "GenericModule.kvp")


def test_a_preset_still_comes_in(tmp_path: Path) -> None:
    """The way it was before."""
    write_json(tmp_path / "a.json", {"name": "a", "settings": {"ExpRate": "4"}})
    assert presets.bring(tmp_path / "a.json").dicValues == {"ExpRate": "4.000000"}


def test_the_window_asks_about_the_rest(window, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Name, passwords and ports only come along when somebody wants them."""
    from PySide6.QtWidgets import QFileDialog

    from xkpal.ui.pages.world import Brought

    (tmp_path / "PalWorldSettings.ini").write_text(OLD, "utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_tupAll: (str(tmp_path / "PalWorldSettings.ini"), ""))
    window.open("world")
    lstWanted = [False, True]

    def answer(frmBrought: Brought) -> int:
        """Looks at it like a person, and says yes."""
        strAll = frmBrought.words()
        assert "bIsUseCloudThing" in strAll and "DeathPenalty" in strAll and "hidden" not in strAll
        frmBrought.chkPersonal.setChecked(lstWanted.pop(0))
        return 1

    monkeypatch.setattr(Brought, "exec", answer)
    window.page._import()
    assert window.page.dicDraft["ExpRate"] == "3.000000" and "ServerName" not in window.page.dicDraft
    window.page._import()
    assert window.page.dicDraft["ServerName"] == '"My old server"'
