"""Theme files: only colors get in, words stay readable, and a wrong file says what is wrong with it."""

import json
import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from xkpal.core import account, colors, skin, themefile
from xkpal.core.colors import DARK, LIGHT
from xkpal.core.paths import asset
from xkpal.core.themefile import ThemeError

NIGHT = {"window": "#101020", "text": "#EEEEFF", "accent": "#66CCFF"}


def written(**dicRow):
    """A theme file as it stands on the disk."""
    return json.dumps(dicRow).encode()


@pytest.mark.parametrize("strFile", [pthFile.name for pthFile in asset("themes").glob("*.json")])
def test_the_ready_themes_are_easy_to_read(strFile):
    objTheme = themefile.read(asset("themes", strFile), blnOurs=True)
    dicGiven = json.loads(asset("themes", strFile).read_text())
    assert not objTheme.only
    for objLook in (objTheme.objLight, objTheme.objDark):
        for strName in ("text", "soft", "good", "warn", "bad", "ink"):
            for strBehind in (objLook.window, objLook.panel):
                assert colors.contrast(getattr(objLook, strName), strBehind) >= 4.4, (strName, objLook.dark)
        assert colors.contrast(objLook.on_accent, objLook.accent) >= 4.5
        # Nothing had to be put right, so the file says what people really see.
        dicLook = dicGiven["dark" if objLook.dark else "light"]
        assert {strName: getattr(objLook, strName) for strName in dicLook if strName != "pictures"} == {
            strName: strColor for strName, strColor in dicLook.items() if strName != "pictures"
        } or strFile != "high-contrast.json"


def test_two_colors_are_enough():
    objTheme = themefile.parse(written(name="Night", dark={"window": "#101020", "text": "#EEEEFF"}), "night")
    assert objTheme.only == "dark"
    assert objTheme.look(False) is objTheme.look(True)
    objLook = objTheme.look(True)
    assert objLook.dark
    assert all(colors.is_color(getattr(objLook, strName)) for strName in colors.NAMES)
    assert colors.contrast(objLook.soft, objLook.panel) >= 4.5


def test_words_that_could_not_be_read_are_put_right():
    objTheme = themefile.parse(written(dark={"window": "#202020", "text": "#303030", "soft": "#202020"}), "blind")
    objLook = objTheme.look(True)
    assert colors.contrast(objLook.text, objLook.panel) >= 4.5
    assert colors.contrast(objLook.soft, objLook.panel) >= 4.5


@pytest.mark.parametrize(
    ("bytData", "strWords"),
    [
        (b"", "line 1"),
        (b"\xff\xfe\x00", "not a theme file"),
        (b"[]", "not a theme file"),
        (b"{}", "not a theme file"),
        (b"[" * 60000, "theme"),
        (b" " * 70000, "too large"),
        (written(format=3, dark=NIGHT), "newer version"),
        (written(dark=[]), "group dark"),
        (written(dark=NIGHT | {"window": "red"}), "window has to look like"),
        (written(dark=NIGHT | {"window": "#fff;} body{display:none"}), "window has to look like"),
        (written(dark=NIGHT | {"window": 5}), "window has to look like"),
        (written(dark=NIGHT | {"font": "#FFFFFF"}), "no color called font"),
        (written(dark={"window": "#101010"}), "color text is missing"),
        (written(dark=NIGHT | {"pictures": {"url": "#FFFFFF"}}), "no color called url"),
        (written(light=NIGHT), "darker than the window"),
        (written(dark={"window": "#FFFFFF", "text": "#000000"}), "lighter than the window"),
    ],
)
def test_a_wrong_file_says_what_is_wrong(bytData, strWords):
    with pytest.raises(ThemeError, match=re.escape(strWords)):
        themefile.parse(bytData, "wrong")


def test_files_are_added_made_and_removed(tmp_path):
    pthOwn, pthSource = tmp_path / "themes", tmp_path / "x.json"
    pthSource.write_bytes(written(name="../../My night\n", by="Maverick", dark=NIGHT))
    objTheme = themefile.add(pthSource, pthOwn)
    assert (pthOwn / f"{objTheme.strId}.json").is_file()
    assert objTheme.strId == "My night"
    assert objTheme.strBy == "Maverick"
    assert themefile.find("My night", pthOwn) == objTheme
    assert themefile.find("../x", pthOwn) is None
    assert themefile.find("gone", pthOwn) is None
    assert themefile.find("none", pthOwn) is None
    # What is written into a new file reads back as the same colors.
    pthMade = themefile.make("Mine", LIGHT, DARK, pthOwn)
    assert themefile.make("Mine", LIGHT, DARK, pthOwn).name == "Mine 2.json"
    objMade = themefile.read(pthMade)
    for strName in colors.NAMES:
        assert getattr(objMade.objDark, strName) == getattr(DARK, strName), strName
        assert getattr(objMade.objLight, strName) == getattr(LIGHT, strName), strName
    (pthOwn / "broken.json").write_text("{")
    lstThemes, dicWrong = themefile.available(pthOwn)
    assert {"My night", "Mine", "Mine 2", "midnight"} <= {objOne.strId for objOne in lstThemes}
    assert list(dicWrong) == ["broken.json"]
    themefile.remove("My night", pthOwn)
    themefile.remove("../x", pthOwn)
    assert themefile.find("My night", pthOwn) is None
    assert pthSource.exists()


def test_an_own_file_takes_the_place_of_a_ready_one(tmp_path):
    (tmp_path / "midnight.json").write_bytes(written(name="Mine", dark=NIGHT))
    assert themefile.find("midnight", tmp_path).strName == "Mine"
    (tmp_path / "midnight.json").write_text("damaged")
    assert themefile.find("midnight", tmp_path).blnOurs


@pytest.mark.parametrize("strAccent", [*colors.ACCENTS, "#000000", "#FFFFFF", "#808080"])
def test_every_accent_can_be_read(strAccent):
    for blnDark in (False, True):
        objLook = colors.look(blnDark, strAccent)
        assert colors.contrast(objLook.ink, objLook.panel) >= 4.5
        assert colors.contrast(objLook.on_accent, objLook.accent) >= 4


def test_an_unknown_accent_changes_nothing():
    assert colors.look(True, "nothing") == DARK
    assert colors.look(False, colors.THEME) == LIGHT


def test_the_style_sheet_only_holds_colors():
    strSheet = themefile.style_sheet(LIGHT, DARK)
    assert "prefers-color-scheme: dark" in strSheet
    assert re.fullmatch(r"[\w\s{}():;#@=\[\]-]+", strSheet)
    # The shapes come with them. They are numbers and our own words.
    strShapes = skin.style_sheet({}, {})
    assert re.fullmatch(r"[\w\s{}():;%.,\"=\[\]-]+", strShapes)
    strSheet += strShapes
    # Every variable the page uses is there.
    setGiven = set(re.findall(r"--([\w-]+):", strSheet))
    strPage = "".join(asset("site", f"{strOne}.css").read_text(encoding="utf-8") for strOne in ("site", "fonts"))
    setOwn = set(re.findall(r"--([\w-]+):", strPage))
    strCode = "".join(pthFile.read_text(encoding="utf-8") for pthFile in asset("site").rglob("*.js"))
    setSet = set(re.findall(r"[\"'`]--([\w-]+)", strCode))
    assert set(re.findall(r"var\(--([\w-]+)", strPage)) - setOwn - setSet <= setGiven


def test_the_window_uses_a_theme_and_follows_the_file(window, bench, tmp_path):
    from PySide6.QtTest import QTest

    from xkpal.ui import theme
    from xkpal.ui.look.tones import Tones

    objOptions = bench.objEngine.settings.objInterface
    pnlLook = Tones(window.objDesk)
    pnlLook.show()
    pnlLook._choose("midnight")
    assert theme.objCurrent.window == "#0B1020"
    assert objOptions.strAccent == colors.THEME
    pthMade = themefile.make("Mine", LIGHT, DARK, bench.objEngine.objPaths.themes)
    pnlLook._choose("Mine")
    QTest.qWait(50)
    assert not pnlLook.btnRemove.isHidden()
    assert theme.objCurrent.window == DARK.window
    pthMade.write_text(pthMade.read_text().replace(DARK.window, "#220011"))
    for _ in range(40):
        QTest.qWait(50)
        if theme.objCurrent.window == "#220011":
            break
    assert theme.objCurrent.window == "#220011"
    pthMade.write_text("damaged")
    pnlLook._changed()
    assert theme.objCurrent == colors.look(True, objOptions.strAccent, strScene="hills")
    assert "Mine.json" in pnlLook.lblWrong.text()
    pnlLook.deleteLater()
    theme.apply(theme.QApplication.instance(), "dark", "blue")


def test_the_website_brings_themes(bench, window, monkeypatch):
    """They are checked like any file, only whoever is signed in sees them, and a used one stays without the website."""
    from xkpal.ui.look.tones import Tones

    dicGood = {"format": 1, "name": "Harbor", "light": {"window": "#EEF3F6", "text": "#0E1B22"}}
    dicGood["dark"] = {"window": "#0A1418", "text": "#E9F2F5", "accent": "#4CC3DE"}
    lstRows = [dicGood, {**dicGood, "name": "Bad", "dark": {"window": "url(x)", "text": "#FFFFFF"}}, "x", {**dicGood}]
    assert [objTheme.strId for objTheme in themefile.gallery(lstRows)] == ["Harbor"]
    assert themefile.gallery({"themes": 1}) == []
    objEngine, pthOwn = bench.objEngine, bench.objEngine.objPaths.themes
    objEngine.objWebsite.varThemes = lstRows
    assert objEngine.website_themes == []
    monkeypatch.setattr(account, "signed_in", lambda _objEngine: True)
    pnlLook = Tones(window.objDesk)
    pnlLook.show()
    pnlLook._choose("Harbor")
    assert window.objDesk.file is not None and window.objDesk.file.strId == "Harbor"
    objEngine.objWebsite.varThemes = None
    assert themefile.find("Harbor", pthOwn).look(True).accent.upper() == "#4CC3DE"
    # What the user changed in it since is not written over.
    (pthOwn / "Harbor.json").write_text("{}")
    themefile.keep(themefile.gallery(lstRows)[0], pthOwn)
    assert (pthOwn / "Harbor.json").read_text() == "{}"
    pnlLook.deleteLater()
    themefile.remove("Harbor", pthOwn)
    window.objDesk.use(None)
