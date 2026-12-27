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
WHOLE = {setting.key: setting.default for setting in catalog.SETTINGS}
ENGINE = "[Core.System]\nPaths=../../../Engine/Content\nPaths=%GAMEDIR%Content\nPaths=../../../Engine/Plugins/FX/Niagara/Content\n"


class Desk:
    def __init__(self, folder: Path) -> None:
        self.layout = ServerLayout(folder / "server", windows=False)
        self.layout.config.mkdir(parents=True)
        self.folder = folder
        self.launch = LaunchSettings()
        self.layout.default_world_settings.write_text(ini.render(WHOLE))
        self.open()

    def open(self) -> None:
        self.world = WorldConfig(self.layout, self.folder / "waiting.json")
        self.engine = EngineConfig(self.layout, self.folder / "waiting-engine.json")

    def put(self, text: str) -> None:
        self.layout.world_settings.write_text(text, encoding="utf-8")

    def check(self) -> dict[str, doctor.Finding]:
        found = doctor.check(self.layout, self.world, self.engine, self.launch)
        assert len({item.id for item in found}) == len(found)
        return {item.id: item for item in found}

    def fix(self, *ids: str, now: bool = True) -> dict[str, str]:
        found = self.check()
        chosen = [found[name] for name in ids] if ids else [item for item in found.values() if not item.advice]
        doctor.fix(chosen, self.world, self.engine, self.launch, now=now)
        return self.world.raw()


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    return Desk(tmp_path)


def line(**changes: str) -> str:
    return ini.render({**WHOLE, **changes})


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
    found = desk.check()
    assert damage in found["damage"].text
    values = desk.fix()
    assert float(values["ExpRate"]) == 2.5
    assert values["ServerName"] == '"My server"'
    assert values["DeathPenalty"] == "All"
    assert desk.check() == {}
    assert (desk.layout.config / "PalWorldSettings.ini.before-repair").read_text(encoding="utf-8") == text
    # The strict reader stands for the server's own.
    assert ini.load(desk.layout.world_settings) == {**WHOLE, **values}


def test_other_sections_outlive_a_repair(desk: Desk) -> None:
    desk.put("[Before]\nA=1\n\n" + HEAD + "OptionSettings=(ExpRate=2,\nPalCaptureRate=3\n\n[After]\nB=2\n")
    desk.fix()
    text = desk.layout.world_settings.read_text()
    assert "[Before]\nA=1" in text and "[After]\nB=2" in text
    assert text.count("OptionSettings") == 1
    assert float(ini.parse(text)["PalCaptureRate"]) == 3


def test_lists_without_brackets(desk: Desk) -> None:
    desk.put(HEAD + "OptionSettings=(CrossplayPlatforms=Steam,Xbox,ExpRate=2,DenyTechnologyList=A,B)\n")
    values = desk.fix()
    assert values["CrossplayPlatforms"] == "(Steam,Xbox)"
    assert catalog.to_python(catalog.BY_KEY["DenyTechnologyList"], values["DenyTechnologyList"]) == ["A", "B"]
    assert "Epic" in desk.check()["platforms"].title
    assert "Epic" in desk.fix("platforms")["CrossplayPlatforms"]


def test_wrong_names(desk: Desk) -> None:
    values = {key: value for key, value in WHOLE.items() if key not in ("ExpRate", "DeathPenalty")}
    values["bEnableDefenseOtherGuildPlayer"] = "False"
    wrong = {
        "exprate": "3",
        "bDeathPenalty": "All",
        "bUseDefenseOtherGuildPlayer": "True",
        "PalCaptureRat": "2",
        "Zebra": "1",
    }
    desk.put(ini.render(values | wrong))
    found = desk.check()
    assert found["name:Zebra"].advice
    fixed = desk.fix()
    assert (fixed["ExpRate"], fixed["DeathPenalty"], fixed["bEnableDefenseOtherGuildPlayer"]) == ("3", "All", "True")
    assert fixed["PalCaptureRate"] == "2"
    assert fixed["Zebra"] == "1"
    assert set(desk.check()) == {"name:Zebra"}
    assert "Zebra" not in desk.fix("name:Zebra")


def test_a_newer_setting_is_left_alone(desk: Desk) -> None:
    desk.layout.default_world_settings.write_text(ini.render(WHOLE | {"NewThing": "5"}))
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
    assert desk.check()["value:DeathPenalty"].advice


def test_passwords_are_never_shown(desk: Desk) -> None:
    desk.put(line(AdminPassword="hunter22").replace("AdminPassword=", "AdminPassword=first1,AdminPassword="))
    found = desk.check()
    assert {"value:AdminPassword", "twice:AdminPassword"} == set(found)
    assert not any("hunter22" in item.title + item.text or "first1" in item.title + item.text for item in found.values())
    assert desk.fix()["AdminPassword"] == '"hunter22"'


def test_settings_in_the_wrong_file(desk: Desk) -> None:
    desk.layout.default_world_settings.write_text(line(ServerName='"Mine"', ExpRate="4"))
    desk.put("")
    found = desk.check()
    assert "2 settings" in found["example"].text
    assert found["missing"].title == "The settings file is empty"
    values = ini.load(desk.layout.world_settings) or desk.fix()
    assert (values["ServerName"], values["ExpRate"]) == ('"Mine"', "4")
    assert ini.load(desk.layout.world_settings)["ExpRate"] == "4"
    assert desk.check() == {}


def test_settings_from_the_other_system(desk: Desk) -> None:
    other = desk.layout.saved / "Config" / "WindowsServer"
    other.mkdir()
    (other / "PalWorldSettings.ini").write_text(line(PalCaptureRate="2"))
    assert "Windows" in desk.check()["system"].title
    assert desk.fix()["PalCaptureRate"] == "2"
    assert desk.check() == {}


def test_a_fix_can_wait_for_the_server_to_close(desk: Desk) -> None:
    text = HEAD + "OptionSettings=(ExpRate=2,\nbUseDefenseOtherGuildPlayer=True)\n"
    desk.put(text)
    desk.fix(now=False)
    assert desk.layout.world_settings.read_text() == text
    assert desk.check() == {}
    assert "bUseDefenseOtherGuildPlayer" in desk.world.pending()
    # The server writes its own values over the file as it closes, and the app may have been opened again.
    desk.put(ini.render(WHOLE))
    desk.open()
    desk.world.hold({"PalCaptureRate": "3"})
    assert desk.world.apply_waiting()
    values = ini.load(desk.layout.world_settings)
    assert (values["ExpRate"], values["PalCaptureRate"], values["bEnableDefenseOtherGuildPlayer"]) == ("2", "3", "True")
    assert "bUseDefenseOtherGuildPlayer" not in values
    assert not desk.world.whole


def test_ports_flags_and_difficulty(desk: Desk) -> None:
    desk.put(line(RESTAPIEnabled="True", RCONEnabled="True", RCONPort="8212", Difficulty="Hard"))
    desk.launch.extra = '-useperfthreads -port=9000 "-log file"'
    found = desk.check()
    assert {name for name, item in found.items() if item.advice} == {"difficulty", "threads"}
    assert desk.fix("ports")["RCONPort"] == "25575"
    desk.fix("threads")
    desk.fix("port")
    assert desk.launch.extra == '"-log file"'
    assert set(desk.check()) == {"difficulty"}


def test_read_only_files(desk: Desk) -> None:
    desk.put(line())
    desk.layout.world_settings.chmod(0o444)
    assert set(desk.check()) == {"locked"}
    desk.fix()
    assert desk.check() == {}


def test_pasted_settings(desk: Desk) -> None:
    names = desk.world.defaults()
    assert doctor.filled("ExpRate=2,5\nPalCaptureRat = 3x\nnonsense\n", names) == {
        "ExpRate": "2.500000",
        "PalCaptureRate": "3.000000",
    }
    assert doctor.filled(line(ServerName='"A, b=c"'), names)["ServerName"] == '"A, b=c"'
    assert doctor.filled("hello there", names) == {}
    assert doctor.filled("", names) == {}


def test_tick_rate_leaves_the_rest_of_the_file(desk: Desk) -> None:
    path = desk.engine.path
    path.write_bytes(ENGINE.replace("\n", "\r\n").encode())
    desk.engine.write({"tick_rate": 120, "raised_data": True})
    assert desk.engine.now() == Tuning(120, True)
    text = path.read_bytes().decode()
    assert text.count("Paths=") == 3 and "\n" not in text.replace("\r\n", "")
    assert "[/Script/OnlineSubsystemUtils.IpNetDriver]" in text and "NetServerMaxTickRate=120" in text
    desk.engine.write({"tick_rate": 90})
    assert path.read_text().count("NetServerMaxTickRate") == 1
    desk.engine.write({"tick_rate": 0, "raised_data": False})
    assert path.read_text().strip() == ENGINE.strip()
    with pytest.raises(ValueError):
        desk.engine.write({"tick_rate": 5000})


def test_tick_rate_without_a_file(desk: Desk) -> None:
    desk.engine.write({"tick_rate": 90})
    assert desk.engine.path.read_text() == f"[{tuning.NET}]\nNetServerMaxTickRate=90\nLanServerMaxTickRate=90\n"
    desk.engine.write({"tick_rate": 0})
    assert desk.engine.path.read_text() == ""


def test_speed_can_wait_for_the_server_to_close(desk: Desk) -> None:
    desk.engine.path.write_text(ENGINE)
    desk.engine.hold({"tick_rate": 120})
    assert (desk.engine.now().tick_rate, desk.engine.wanted().tick_rate) == (0, 120)
    desk.open()
    assert desk.engine.waiting == {"tick_rate": 120}
    desk.engine.hold({"tick_rate": 0})
    assert not desk.engine.waiting
    desk.engine.hold({"tick_rate": 30})
    desk.engine.apply_waiting()
    assert desk.engine.now().tick_rate == 30 and not desk.engine.waiting


def test_a_tick_rate_in_the_wrong_place_is_moved(desk: Desk) -> None:
    desk.put(line())
    desk.engine.path.write_text(ENGINE + "NetServerMaxTickRate=90\n")
    assert "90" in desk.check()["place"].text
    desk.fix()
    assert desk.engine.now().tick_rate == 90
    assert tuning.misplaced(desk.engine.text()) == 0
    assert desk.check() == {}
    desk.engine.write({"tick_rate": 30})
    assert desk.check()["rate"].advice


def test_speeds_are_averaged_and_kept(tmp_path: Path) -> None:
    log = SpeedLog(tmp_path / "speeds.json")
    log.note(0, 60, 10, 90, 1, at=60)
    assert log.rows() == []
    for index, fps in enumerate((58, 60, 62)):
        log.note(0, 60, fps, 20, 2, at=1000 + index * 15)
    log.note(0, 60, 1, 1, 1, at=1031)
    log.note(0, 120, 110, 40, 2, at=2000)
    log.keep()
    rows = SpeedLog(tmp_path / "speeds.json").rows()
    assert [(row.tick_rate, row.readings, row.fps, row.cpu) for row in rows] == [(60, 3, 60, 20), (120, 1, 110, 40)]
    log.clear()
    assert SpeedLog(tmp_path / "speeds.json").rows() == []
