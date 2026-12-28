"""The whole look: shapes and backgrounds, what is where, and all of it in one file."""

from __future__ import annotations

import json
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from test_airlock import SECRET, picture, with_notes
from xkpal.core import arrangement, colors, lookfile, skin, themefile
from xkpal.core.airlock import AirlockError, gate
from xkpal.core.lookhistory import LookHistory
from xkpal.core.settings.app import InterfaceSettings
from xkpal.core.themefile import ThemeError

EVERYTHING = tuple(lookfile.PARTS)


def look(**dicMore: object) -> bytes:
    """A theme file with something of everything."""
    dicRow = {
        "format": 2,
        "name": "Cave",
        "by": "Maverick",
        "dark": {"window": "#101020", "text": "#EEEEFF"},
        "shape": {"style": "windows", "cards": 4, "chosen": "bar"},
        "see_through": {"cards": 20},
        "background": {"place": "window", "dim": 30},
        "arrangement": {
            "pages": ["mods", "dashboard"],
            "pages_away": ["map", "settings", "gone"],
            "names": {"mods": "Extras"},
        },
    }
    return json.dumps(dicRow | dicMore).encode()


def packed(pthFile: Path, dicInside: dict[str, bytes]) -> Path:
    """A look file with these files in it."""
    with zipfile.ZipFile(pthFile, "w") as filAll:
        for strName, bytOne in dicInside.items():
            filAll.writestr(strName, bytOne)
    return pthFile


# Shapes


@pytest.mark.parametrize(
    ("dicMore", "strWords"),
    [
        ({"shape": {"cards": 900}}, "0 to 32"),
        ({"shape": {"cards": True}}, "0 to 32"),
        ({"shape": {"chosen": "red;}"}}, "soft, fill, bar, gray"),
        ({"shape": {"url": "x"}}, "nothing called url"),
        ({"shape": []}, "group shape"),
        ({"background": {"motion": 1}}, "true, false"),
    ],
)
def test_a_wrong_shape_says_what_it_may_be(dicMore: dict, strWords: str) -> None:
    with pytest.raises(ThemeError, match=strWords):
        themefile.parse(look(**dicMore), "x")


def test_own_choices_come_on_top_of_the_theme_and_the_system() -> None:
    objTheme = themefile.parse(look(), "cave")
    objOptions = InterfaceSettings(dicLook={"shape.cards": 10, "shape.boxes": "wrong", "gone": 1})
    objSkin = skin.worn(objOptions, objTheme, "mac")
    assert (objSkin.strStyle, objSkin.intCards, objSkin.intButtons, objSkin.intBoxes) == ("windows", 10, 5, 5)
    assert (objSkin.intSeeCards, objSkin.intSeeSide, objSkin.whole) == (20, skin.GLASS["intSeeSide"], True)
    objPlain = skin.worn(InterfaceSettings(), None, "gnome")
    assert (objPlain.intButtons, objPlain.intSeeCards, objPlain.strScene) == (
        9,
        skin.GLASS["intSeeCards"],
        "hills",
    )
    objTop = skin.worn(InterfaceSettings(dicLook={"background.place": "header"}), None, "gnome")
    assert (objTop.intSeeCards, objTop.whole) == (0, False)


def test_words_on_a_picture_can_always_be_read() -> None:
    for objLook in (colors.DARK, colors.LIGHT):
        for lstBehind in (["#FFFFFF", "#000000"], ["#808080"], ["#FF0000", "#00FF00"]):
            for intSee in (0, 40, 90):
                dblVeil = skin.veil(objLook, lstBehind, intSee)
                for strOne in lstBehind:
                    strShown = colors.mixed(strOne, objLook.window, dblVeil)
                    assert colors.contrast(objLook.text, strShown) >= colors.TEXT - 0.05
    assert skin.veil(colors.DARK, ["#101010"], 0, 35) == 0.35


def test_the_site_gets_a_set_for_each_system_and_nothing_but_values() -> None:
    strAll = skin.style_sheet({}, {})
    for strStyle in skin.STYLES:
        assert f"data-os={strStyle}" in strAll
    strOne = skin.style_sheet({"shape.style": "ios"}, {"shape.cards": 3})
    assert "data-os" not in strOne
    assert "--corner: 3px;" in strOne


# What is where


def test_new_pages_stand_where_they_usually_do() -> None:
    assert arrangement.placed("abcde", ["d", "a", "x", "a"]) == ["d", "e", "a", "b", "c"]
    assert arrangement.placed("abc", []) == ["a", "b", "c"]
    objOptions = InterfaceSettings(lstPages=["mods"], lstPagesAway=["map", "settings"], dicPageNames={"mods": "Extras"})
    lstPages = arrangement.pages(objOptions)
    assert "map" not in lstPages
    assert "settings" in lstPages
    assert arrangement.name(objOptions, "mods") == "Extras"
    assert set(arrangement.pages(objOptions, blnAll=True)) == set(arrangement.PAGES)


def test_an_arrangement_from_a_file_holds_nothing_unknown() -> None:
    dicRow = arrangement.checked({"pages": ["mods", 5, "mods", "x"], "names": {"mods": " A\n<b>" + "x" * 90, "map": None}})
    assert dicRow["pages"] == ["mods"]
    assert dicRow["names"] == {"mods": ("A<b>" + "x" * 90)[: arrangement.LONGEST]} or len(dicRow["names"]["mods"]) == 30
    assert arrangement.checked("nonsense")["cards"] == []


# The file


def test_a_look_goes_out_and_comes_back_the_same(tmp_path: Path) -> None:
    pthThemes, pthFile = tmp_path / "themes", tmp_path / "mine.xktheme"
    (tmp_path / "holiday.jpg").write_bytes(with_notes(picture("JPEG"), ".jpg"))
    objMine = InterfaceSettings(
        strAccent="#AA3355",
        strLandscape="own",
        strPicture=str(tmp_path / "holiday.jpg"),
        dicLook={"shape.cards": 3, "background.place": "window", "background.dim": 40},
        lstPages=["mods"],
        lstPagesAway=["map"],
        dicPageNames={"console": "Terminal"},
        lstCardsAway=["events"],
        dicColors={"dark": {"panel": "#332244", "switch": "#FFAA00"}},
    )
    lookfile.save(objMine, pthThemes, pthFile, "My look", "Maverick", tmp_path)
    assert SECRET not in pthFile.read_bytes()
    with gate.closed(tmp_path) as pthFolder:
        objIncoming = lookfile.open_look(pthFile, pthFolder)
        assert objIncoming.parts == list(EVERYTHING)
        assert not pthThemes.exists()
        objTheme = lookfile.keep(objIncoming, EVERYTHING, pthThemes)
    assert not pthFolder.exists()
    objOther = InterfaceSettings(dicLook={"shape.cards": 20, "shape.rows": 1})
    objSteps = LookHistory(tmp_path / "looks.json")
    objSteps.remember(objOther)
    lookfile.use(objOther, objTheme, EVERYTHING)
    objFound = themefile.find(objOther.strThemeFile, pthThemes)
    objSkin, objWanted = skin.worn(objOther, objFound), skin.worn(objMine, None)
    assert (objSkin.intCards, objSkin.intDim, objSkin.strKind, objSkin.whole) == (3, 40, "file", True)
    assert objSkin.strStyle == objWanted.strStyle
    assert objSkin.pthFile == pthThemes / "My look" / "background.jpg"
    assert objOther.dicLook == {"shape.rows": 1}
    assert arrangement.row(objOther) == arrangement.row(objMine)
    for blnDark in (True, False):
        # The file names the colors of the symbols as well, even when they are the usual ones.
        objBack = replace(colors.look(blnDark, objOther.strAccent, objFound), pictures={})
        assert objBack == colors.look(blnDark, objMine.strAccent, None, objMine.dicColors)
    # One step back, and one forward again.
    objSteps = LookHistory(tmp_path / "looks.json")
    assert objSteps.undo(objOther)
    assert (objOther.strThemeFile, objOther.dicLook["shape.cards"], objOther.lstPagesAway) == ("", 20, [])
    assert not objSteps.can_undo
    assert objSteps.redo(objOther)
    assert objOther.strThemeFile == "My look"
    themefile.remove("My look", pthThemes)
    assert skin.worn(objOther, themefile.find("My look", pthThemes)).pthFile is None


def test_only_the_wanted_parts_are_taken(tmp_path: Path) -> None:
    pthFile = tmp_path / "cave.json"
    pthFile.write_bytes(look())
    objOptions = InterfaceSettings(strAccent="green")
    with gate.closed(tmp_path) as pthFolder:
        objTheme = lookfile.keep(lookfile.open_look(pthFile, pthFolder), {lookfile.SHAPES}, tmp_path / "themes")
    lookfile.use(objOptions, objTheme, {lookfile.SHAPES})
    assert objOptions.strAccent == "green"
    assert objOptions.strLandscape == "hills"
    assert not objOptions.lstPages
    assert not any(strKey.startswith("background.") for strKey in objTheme.dicSkin)
    assert colors.look(True, "blue", objTheme) == colors.look(True, "blue")
    assert not objTheme.only


@pytest.mark.parametrize(
    "dicInside",
    [
        {"theme.json": look(), "run.exe": b"MZ"},
        {"theme.json": look(), "background.png": b"MZ\x90\0" + b"\0" * 90},
        {"theme.json": look(), "background.png": picture(), "background.jpg": picture("JPEG")},
        {"background.png": picture()},
        {"theme.json": b"{"},
    ],
)
def test_a_look_with_something_else_in_it_changes_nothing(tmp_path: Path, dicInside: dict[str, bytes]) -> None:
    pthFile = packed(tmp_path / "x.xktheme", dicInside)
    with gate.closed(tmp_path) as pthFolder, pytest.raises((AirlockError, ThemeError)):
        lookfile.open_look(pthFile, pthFolder)
    assert [pthOne.name for pthOne in tmp_path.iterdir()] == ["x.xktheme"]


def test_a_scanner_that_warns_stops_it(tmp_path: Path) -> None:
    def warn(_pthFile: Path) -> None:
        """A virus scanner that found something."""
        raise AirlockError("Found something")

    pthFile = packed(tmp_path / "x.xktheme", {"theme.json": look()})
    with gate.closed(tmp_path) as pthFolder, pytest.raises(AirlockError, match="Found something"):
        lookfile.open_look(pthFile, pthFolder, fncInspect=warn)


def test_the_own_background_is_a_clean_copy(tmp_path: Path) -> None:
    pthOwn = tmp_path / "backgrounds"
    (tmp_path / "a.png").write_bytes(with_notes(picture(), ".png"))
    pthFirst = lookfile.take_background(tmp_path / "a.png", pthOwn)
    assert SECRET not in pthFirst.read_bytes()
    pthSecond = lookfile.take_background(tmp_path / "a.png", pthOwn)
    assert list(pthOwn.iterdir()) == [pthSecond]
    (tmp_path / "b.png").write_text("nothing")
    with pytest.raises(AirlockError):
        lookfile.take_background(tmp_path / "b.png", pthOwn)
    assert list(pthOwn.iterdir()) == [pthSecond]


def test_own_colors_take_the_ones_that_belong_to_them_along() -> None:
    objUsual = colors.look(True, "blue")
    objMine = colors.look(
        True, "blue", None, {"dark": {"panel": "#402030", "text": "#FFEECC"}, "light": {"panel": "#FFFFFF"}}
    )
    assert (objMine.panel, objMine.text, objMine.window) == ("#402030", "#FFEECC", objUsual.window)
    assert objMine.edge != objUsual.edge
    assert objMine.soft != objUsual.soft
    assert colors.look(False, "blue", None, {"dark": {"panel": "#402030"}}) == colors.look(False, "blue")
    # Nothing but colors that exist is taken.
    assert colors.look(True, "blue", None, {"dark": {"panel": "red;}", "gone": "#FFFFFF"}}) == objUsual


def test_a_light_look_stays_light() -> None:
    objUsual = colors.look(False, "blue")
    assert not colors.fits(objUsual, {"window": "#000000"})
    objMine = colors.look(False, "blue", None, {"light": {"window": "#000000", "panel": "#F0E0D0"}})
    assert (objMine.window, objMine.panel, objMine.dark) == (objUsual.window, "#F0E0D0", False)


def test_a_moved_slider_is_one_step(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dblNow = [100.0]
    monkeypatch.setattr("xkpal.core.lookhistory.time.monotonic", lambda: dblNow[0])
    objOptions, objSteps = InterfaceSettings(), LookHistory(tmp_path / "looks.json")
    for intDim in range(10):
        objSteps.remember(objOptions, "background.dim")
        objOptions.dicLook = {"background.dim": intDim}
        dblNow[0] += 0.2
    dblNow[0] += 5
    objSteps.remember(objOptions, "background.dim")
    objOptions.dicLook = {"background.dim": 60}
    assert objSteps.undo(objOptions)
    assert objOptions.dicLook == {"background.dim": 9}
    assert objSteps.undo(objOptions)
    assert objOptions.dicLook == {}
    assert not objSteps.undo(objOptions)
    # A new change after steps back forgets the steps forward.
    assert objSteps.can_redo
    objSteps.remember(objOptions, "accent")
    assert not objSteps.can_redo


def test_a_damaged_list_of_steps_is_an_empty_one(tmp_path: Path) -> None:
    pthFile = tmp_path / "looks.json"
    for strText in ("{", "[]", '{"back": [{"strAccent": 4}], "forward": 3}'):
        pthFile.write_text(strText, encoding="utf-8")
        assert not LookHistory(pthFile).can_undo
