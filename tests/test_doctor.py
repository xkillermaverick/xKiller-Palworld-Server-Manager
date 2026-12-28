"""Damaged and misunderstood settings files, and the server's speed."""

from __future__ import annotations

from pathlib import Path

import pytest

from xkpal.core import catalog, doctor, ini, tuning
from xkpal.core.layout import ServerLayout
from xkpal.core.settings import LaunchSettings
from xkpal.core.tuning import EngineConfig, SpeedLog, Tuning
from xkpal.core.worldconfig import WorldConfig

HEAD = f"[{ini.SECTION}]\n"
WHOLE = {objSetting.strKey: objSetting.strDefault for objSetting in catalog.SETTINGS}
ENGINE = "[Core.System]\nPaths=../../../Engine/Content\nPaths=%GAMEDIR%Content\nPaths=../../../Engine/Plugins/FX/Niagara/Content\n"


class Desk:
    """A server folder with its settings, without a running server."""

    def __init__(self, pthFolder: Path) -> None:
        """Lays out the folder with good settings."""
        self.objLayout = ServerLayout(pthFolder / "server", blnWindows=False)
        self.objLayout.config.mkdir(parents=True)
        self.pthFolder = pthFolder
        self.objLaunch = LaunchSettings()
        self.objLayout.default_world_settings.write_text(ini.render(WHOLE))
        self.open()

    def open(self) -> None:
        """Reads the files again, like a new start of the app."""
        self.objWorld = WorldConfig(self.objLayout, self.pthFolder / "waiting.json")
        self.objEngine = EngineConfig(self.objLayout, self.pthFolder / "waiting-engine.json")

    def put(self, strText: str) -> None:
        """Writes the settings file."""
        self.objLayout.world_settings.write_text(strText, encoding="utf-8")

    def check(self) -> dict[str, doctor.Finding]:
        """Everything the check finds, by name."""
        lstFound = doctor.check(self.objLayout, self.objWorld, self.objEngine, self.objLaunch)
        assert len({objItem.strId for objItem in lstFound}) == len(lstFound)
        return {objItem.strId: objItem for objItem in lstFound}

    def fix(self, *strIds: str, blnNow: bool = True) -> dict[str, str]:
        """Fixes the named findings, or everything that is wrong, and returns the settings."""
        dicFound = self.check()
        lstChosen = (
            [dicFound[strName] for strName in strIds]
            if strIds
            else [objItem for objItem in dicFound.values() if not objItem.blnAdvice]
        )
        doctor.fix(lstChosen, self.objWorld, self.objEngine, self.objLaunch, blnNow=blnNow)
        return self.objWorld.raw()


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    """A fresh server folder."""
    return Desk(tmp_path)


def line(**strChanges: str) -> str:
    """A good settings file with some changes."""
    return ini.render({**WHOLE, **strChanges})


def test_a_sound_file_has_nothing_to_fix(desk: Desk) -> None:
    desk.put(line(ServerDescription='"Rates: ExpRate=2, PalCaptureRate=3 (fun)"', ExpRate="2", DeathPenalty="all"))
    assert desk.check() == {}


@pytest.mark.parametrize(
    ("text", "damage"),
    [
        ('OptionSettings=(ExpRate=2.5,ServerName="My server",DeathPenalty=All)\n', "heading"),
        (HEAD + 'OptionSettings=(ExpRate=2.5,\nServerName="My server",\n  DeathPenalty=All)\n', "split"),
        (HEAD + 'OptionSettings=(ExpRate=2.5,ServerName="My server",DeathPenalty=All\n', "closing bracket"),
        (HEAD + 'OptionSettings=ExpRate=2.5,ServerName="My server",DeathPenalty=All)\n', "opening bracket"),
        (HEAD + "OptionSettings=(ExpRate=2.5,ServerName=\u201cMy server\u201d,DeathPenalty=All)\n", "curly"),
        (HEAD + 'OptionSettings=(ExpRate=2,5,ServerName="My server",DeathPenalty=All)\n', "decimal"),
        (HEAD + 'OptionSettings=(ExpRate=2.5 ServerName="My server" DeathPenalty=All)\n', "comma"),
        (HEAD + 'OptionSettings=(ExpRate=2.5,ServerName="My server,DeathPenalty=All)\n', "quotation mark"),
        (HEAD + 'OptionSettings=(ServerName="My server,DeathPenalty=All,ExpRate=2.5,ServerPassword="")\n', "quotation"),
        (HEAD + 'ExpRate=2.5\nServerName="My server"\nDeathPenalty=All\n', "not inside"),
        ('[Other]\nA=1\n\nExpRate=2.5\nServerName="My server"\nDeathPenalty=All\n'.partition("\n\n")[2], "not inside"),
        (HEAD + 'OptionSettings (ExpRate=2.5,ServerName="My server",DeathPenalty=All)\n', "equals"),
    ],
)
def test_a_damaged_line_keeps_every_setting(desk: Desk, text: str, damage: str) -> None:
    desk.put(text)
    dicFound = desk.check()
    assert damage in dicFound["damage"].strText
    dicValues = desk.fix()
    assert float(dicValues["ExpRate"]) == 2.5
    assert dicValues["ServerName"] == '"My server"'
    assert dicValues["DeathPenalty"] == "All"
    assert desk.check() == {}
    assert (desk.objLayout.config / "PalWorldSettings.ini.before-repair").read_text(encoding="utf-8") == text
    # The strict reader stands for the server's own.
    assert ini.load(desk.objLayout.world_settings) == {**WHOLE, **dicValues}


def test_other_sections_outlive_a_repair(desk: Desk) -> None:
    desk.put("[Before]\nA=1\n\n" + HEAD + "OptionSettings=(ExpRate=2,\nPalCaptureRate=3\n\n[After]\nB=2\n")
    desk.fix()
    strText = desk.objLayout.world_settings.read_text()
    assert "[Before]\nA=1" in strText and "[After]\nB=2" in strText
    assert strText.count("OptionSettings") == 1
    assert float(ini.parse(strText)["PalCaptureRate"]) == 3


def test_lists_without_brackets(desk: Desk) -> None:
    desk.put(HEAD + "OptionSettings=(CrossplayPlatforms=Steam,Xbox,ExpRate=2,DenyTechnologyList=A,B)\n")
    dicValues = desk.fix()
    assert dicValues["CrossplayPlatforms"] == "(Steam,Xbox)"
    assert catalog.to_python(catalog.BY_KEY["DenyTechnologyList"], dicValues["DenyTechnologyList"]) == ["A", "B"]
    assert "Epic" in desk.check()["platforms"].strTitle
    assert "Epic" in desk.fix("platforms")["CrossplayPlatforms"]


def test_wrong_names(desk: Desk) -> None:
    dicValues = {strKey: strValue for strKey, strValue in WHOLE.items() if strKey not in ("ExpRate", "DeathPenalty")}
    dicValues["bEnableDefenseOtherGuildPlayer"] = "False"
    dicWrong = {
        "exprate": "3",
        "bDeathPenalty": "All",
        "bUseDefenseOtherGuildPlayer": "True",
        "PalCaptureRat": "2",
        "Zebra": "1",
    }
    desk.put(ini.render(dicValues | dicWrong))
    dicFound = desk.check()
    assert dicFound["name:Zebra"].blnAdvice
    dicFixed = desk.fix()
    assert (dicFixed["ExpRate"], dicFixed["DeathPenalty"], dicFixed["bEnableDefenseOtherGuildPlayer"]) == (
        "3",
        "All",
        "True",
    )
    assert dicFixed["PalCaptureRate"] == "2"
    assert dicFixed["Zebra"] == "1"
    assert set(desk.check()) == {"name:Zebra"}
    assert "Zebra" not in desk.fix("name:Zebra")


def test_a_newer_setting_is_left_alone(desk: Desk) -> None:
    desk.objLayout.default_world_settings.write_text(ini.render(WHOLE | {"NewThing": "5"}))
    desk.put(ini.render(WHOLE | {"NewThing": "7"}))
    assert desk.check() == {}


@pytest.mark.parametrize(
    ("key", "raw", "right"),
    [
        ("ExpRate", '"2"', 2.0),
        ("ExpRate", "2x", 2.0),
        ("ExpRate", "150%", 1.5),
        ("ExpRate", "fast", 1.0),
        ("ExpRate", "-1", 0.0),
        ("BaseCampWorkerMaxNum", "80", 50),
        ("ServerReplicatePawnCullDistance", "30000", 15000.0),
        ("bIsPvP", "yes", True),
        ("bIsPvP", '"True"', True),
        ("bIsPvP", "maybe", False),
        ("DeathPenalty", '"All"', "All"),
        ("DeathPenalty", "Items", "Item"),
        ("ServerName", "My server", "My server"),
    ],
)
def test_unusable_values(desk: Desk, key: str, raw: str, right: object) -> None:
    desk.put(line(**{key: raw}))
    assert set(desk.check()) == {f"value:{key}"}
    assert catalog.to_python(catalog.BY_KEY[key], desk.fix()[key]) == right
    assert desk.check() == {}


def test_an_unknown_choice_is_only_advice(desk: Desk) -> None:
    desk.put(line(DeathPenalty="Everything"))
    assert desk.check()["value:DeathPenalty"].blnAdvice


def test_passwords_are_never_shown(desk: Desk) -> None:
    desk.put(line(AdminPassword="hunter22").replace("AdminPassword=", "AdminPassword=first1,AdminPassword="))
    dicFound = desk.check()
    assert {"value:AdminPassword", "twice:AdminPassword"} == set(dicFound)
    assert not any(
        "hunter22" in objItem.strTitle + objItem.strText or "first1" in objItem.strTitle + objItem.strText
        for objItem in dicFound.values()
    )
    assert desk.fix()["AdminPassword"] == '"hunter22"'


def test_settings_in_the_wrong_file(desk: Desk) -> None:
    desk.objLayout.default_world_settings.write_text(line(ServerName='"Mine"', ExpRate="4"))
    desk.put("")
    dicFound = desk.check()
    assert "2 settings" in dicFound["example"].strText
    assert dicFound["missing"].strTitle == "The settings file is empty"
    dicValues = ini.load(desk.objLayout.world_settings) or desk.fix()
    assert (dicValues["ServerName"], dicValues["ExpRate"]) == ('"Mine"', "4")
    assert ini.load(desk.objLayout.world_settings)["ExpRate"] == "4"
    assert desk.check() == {}


def test_settings_from_the_other_system(desk: Desk) -> None:
    pthOther = desk.objLayout.saved / "Config" / "WindowsServer"
    pthOther.mkdir()
    (pthOther / "PalWorldSettings.ini").write_text(line(PalCaptureRate="2"))
    assert "Windows" in desk.check()["system"].strTitle
    assert desk.fix()["PalCaptureRate"] == "2"
    assert desk.check() == {}


def test_a_fix_can_wait_for_the_server_to_close(desk: Desk) -> None:
    strText = HEAD + "OptionSettings=(ExpRate=2,\nbUseDefenseOtherGuildPlayer=True)\n"
    desk.put(strText)
    desk.fix(blnNow=False)
    assert desk.objLayout.world_settings.read_text() == strText
    assert desk.check() == {}
    assert "bUseDefenseOtherGuildPlayer" in desk.objWorld.pending()
    # The server writes its own values over the file as it closes, and the app may have been opened again.
    desk.put(ini.render(WHOLE))
    desk.open()
    desk.objWorld.hold({"PalCaptureRate": "3"})
    assert desk.objWorld.apply_waiting()
    dicValues = ini.load(desk.objLayout.world_settings)
    assert (dicValues["ExpRate"], dicValues["PalCaptureRate"], dicValues["bEnableDefenseOtherGuildPlayer"]) == (
        "2",
        "3",
        "True",
    )
    assert "bUseDefenseOtherGuildPlayer" not in dicValues
    assert not desk.objWorld.blnWhole


def test_ports_flags_and_difficulty(desk: Desk) -> None:
    desk.put(line(RESTAPIEnabled="True", RCONEnabled="True", RCONPort="8212", Difficulty="Hard"))
    desk.objLaunch.strExtra = '-useperfthreads -port=9000 "-log file"'
    dicFound = desk.check()
    assert {strName for strName, objItem in dicFound.items() if objItem.blnAdvice} == {"difficulty", "threads"}
    assert desk.fix("ports")["RCONPort"] == "25575"
    desk.fix("threads")
    desk.fix("port")
    assert desk.objLaunch.strExtra == '"-log file"'
    assert set(desk.check()) == {"difficulty"}


def test_read_only_files(desk: Desk) -> None:
    desk.put(line())
    desk.objLayout.world_settings.chmod(0o444)
    assert set(desk.check()) == {"locked"}
    desk.fix()
    assert desk.check() == {}


def test_pasted_settings(desk: Desk) -> None:
    dicNames = desk.objWorld.defaults()
    assert doctor.filled("ExpRate=2,5\nPalCaptureRat = 3x\nnonsense\n", dicNames) == {
        "ExpRate": "2.500000",
        "PalCaptureRate": "3.000000",
    }
    assert doctor.filled(line(ServerName='"A, b=c"'), dicNames)["ServerName"] == '"A, b=c"'
    assert doctor.filled("hello there", dicNames) == {}
    assert doctor.filled("", dicNames) == {}


def test_tick_rate_leaves_the_rest_of_the_file(desk: Desk) -> None:
    pthLocation = desk.objEngine.pthLocation
    pthLocation.write_bytes(ENGINE.replace("\n", "\r\n").encode())
    desk.objEngine.write({"intTickRate": 120, "blnRaisedData": True})
    assert desk.objEngine.now() == Tuning(120, True)
    strText = pthLocation.read_bytes().decode()
    assert strText.count("Paths=") == 3 and "\n" not in strText.replace("\r\n", "")
    assert "[/Script/OnlineSubsystemUtils.IpNetDriver]" in strText and "NetServerMaxTickRate=120" in strText
    desk.objEngine.write({"intTickRate": 90})
    assert pthLocation.read_text().count("NetServerMaxTickRate") == 1
    desk.objEngine.write({"intTickRate": 0, "blnRaisedData": False})
    assert pthLocation.read_text().strip() == ENGINE.strip()
    with pytest.raises(ValueError):
        desk.objEngine.write({"intTickRate": 5000})


def test_tick_rate_without_a_file(desk: Desk) -> None:
    desk.objEngine.write({"intTickRate": 90})
    assert desk.objEngine.pthLocation.read_text() == f"[{tuning.NET}]\nNetServerMaxTickRate=90\nLanServerMaxTickRate=90\n"
    desk.objEngine.write({"intTickRate": 0})
    assert desk.objEngine.pthLocation.read_text() == ""


def test_speed_can_wait_for_the_server_to_close(desk: Desk) -> None:
    desk.objEngine.pthLocation.write_text(ENGINE)
    desk.objEngine.hold({"intTickRate": 120})
    assert (desk.objEngine.now().intTickRate, desk.objEngine.wanted().intTickRate) == (0, 120)
    desk.open()
    assert desk.objEngine.dicWaiting == {"intTickRate": 120}
    desk.objEngine.hold({"intTickRate": 0})
    assert not desk.objEngine.dicWaiting
    desk.objEngine.hold({"intTickRate": 30})
    desk.objEngine.apply_waiting()
    assert desk.objEngine.now().intTickRate == 30 and not desk.objEngine.dicWaiting


def test_a_tick_rate_in_the_wrong_place_is_moved(desk: Desk) -> None:
    desk.put(line())
    desk.objEngine.pthLocation.write_text(ENGINE + "NetServerMaxTickRate=90\n")
    assert "90" in desk.check()["place"].strText
    desk.fix()
    assert desk.objEngine.now().intTickRate == 90
    assert tuning.misplaced(desk.objEngine.text()) == 0
    assert desk.check() == {}
    desk.objEngine.write({"intTickRate": 30})
    assert desk.check()["rate"].blnAdvice


def test_speeds_are_averaged_and_kept(tmp_path: Path) -> None:
    objLog = SpeedLog(tmp_path / "speeds.json")
    objLog.note(0, 60, 10, 90, 1, dblAt=60)
    assert objLog.rows() == []
    for intIndex, intFps in enumerate((58, 60, 62)):
        objLog.note(0, 60, intFps, 20, 2, dblAt=1000 + intIndex * 15)
    objLog.note(0, 60, 1, 1, 1, dblAt=1031)
    objLog.note(0, 120, 110, 40, 2, dblAt=2000)
    objLog.keep()
    lstRows = SpeedLog(tmp_path / "speeds.json").rows()
    assert [(objRow.intTickRate, objRow.intReadings, objRow.dblFps, objRow.dblCpu) for objRow in lstRows] == [
        (60, 3, 60, 20),
        (120, 1, 110, 40),
    ]
    objLog.clear()
    assert SpeedLog(tmp_path / "speeds.json").rows() == []


def test_a_text_always_gets_its_quotation_marks(desk: Desk) -> None:
    """A name with a space and no marks makes the game ignore every setting, so it can never be written like that."""
    desk.objWorld.write({"ServerName": "My server", "AdminPassword": "secret", "ServerPassword": '"kept"', "ExpRate": "2"})
    strText = (desk.objLayout.config / "PalWorldSettings.ini").read_text(encoding="utf-8")
    assert all(strPart in strText for strPart in ('ServerName="My server"', 'AdminPassword="secret"', "ExpRate=2,"))
    assert 'ServerPassword="kept"' in strText
