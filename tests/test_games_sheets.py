"""The settings of the other games: their start line, and the files they stand in."""

from __future__ import annotations

from pathlib import Path

import pytest

from xkpal.core.games import catalog, form, sheets, words


def _sample(objField: catalog.Field) -> str:
    """A value that this setting takes, and that is not its usual one where there is another."""
    match objField.strKind:
        case "yes":
            return objField.on if objField.strDefault == objField.off else objField.off
        case "choice":
            return next((strOne for strOne, _ in objField.tupChoices if strOne != objField.strDefault), objField.strDefault)
        case "number":
            return f"{objField.dblLow if objField.dblLow is not None else min(3, objField.dblHigh or 3):g}"
        case "list":
            return '["a", "b"]'
    return "Clan & Friends" if objField.blnPlace else "Clan & <Friends>"


def test_what_names_a_folder_has_no_signs_windows_refuses() -> None:
    """On Windows the folder could not be made, and nothing would be saved."""
    objField = next(objGame for objGame in catalog.all_games() if objGame.strId == "avorion").field("GalaxyName")
    assert objField.blnPlace
    assert "folder" in objField.wrong("Clan <1>")
    assert not objField.wrong("Clan 1")


def _begin(objSheet: catalog.Sheet) -> str:
    """The smallest file of this kind that a game would write."""
    if objSheet.strKind == "json":
        return "{}"
    if objSheet.strKind == "xml":
        strTop = str(objSheet.tupRules[0][1]).split("|")[0].strip().strip("/").split("/")[0]
        return f'<?xml version="1.0" encoding="utf-16"?>\r\n<!-- mine -->\r\n<{strTop}>\r\n</{strTop}>\r\n'
    return "; mine\r\n"


@pytest.mark.parametrize("objGame", catalog.all_games(), ids=lambda objGame: objGame.strId)
def test_every_setting_comes_back(objGame: catalog.Game, tmp_path: Path) -> None:
    """Whatever is written into the files of a game is read again, and the start line has no gaps left."""
    dicNew = {objField.strId: _sample(objField) for objField in objGame.shown}
    assert not [objField.strId for objField in objGame.shown if objField.wrong(dicNew[objField.strId])]
    for objSheet in objGame.sheets:
        pthFile = sheets.place(objGame, objSheet, tmp_path, dicNew)
        if pthFile is not None and not objSheet.blnOnly and not pthFile.exists():
            pthFile.parent.mkdir(parents=True, exist_ok=True)
            pthFile.write_bytes(_begin(objSheet).encode())
    setDone = sheets.write(objGame, tmp_path, {}, dicNew, "secret")
    objRead = sheets.read(objGame, tmp_path, dicNew)
    assert objRead.strTrouble == ""
    for objField in objGame.shown:
        if objField.strId in setDone:
            strIs = objRead.dicValues[objField.strId]
            if objField.strKind == "yes":
                assert objField.yes(strIs) == objField.yes(dicNew[objField.strId]), objField.strId
            elif objField.strKind == "list":
                assert "a" in strIs and "b" in strIs, objField.strId
            else:
                assert strIs.strip() == dicNew[objField.strId], objField.strId
    assert not [strWord for strWord in words.arguments(objGame, tmp_path, {}, "pw") if "{{" in strWord]


@pytest.mark.parametrize("objGame", catalog.all_games(), ids=lambda objGame: objGame.strId)
def test_the_page_changes_nothing_by_itself(objGame: catalog.Game) -> None:
    """Every setting goes to the page and back, and is still the same. Otherwise a click would change more than one."""
    dicNow = {objField.strId: objField.strDefault for objField in objGame.shown}
    lstAll, dicRaw = form.settings(objGame, dicNow, {})
    assert {objSetting.strGroup for objSetting in lstAll} <= {strGroup for strGroup, _strName in form.groups(objGame)}
    dicBack = form.changes(objGame, lstAll, dicRaw)
    for objField in objGame.shown:
        strIs, strWas = dicBack.get(objField.strId, objField.strDefault), objField.strDefault
        if objField.strKind == "yes":
            assert objField.yes(strIs) == objField.yes(strWas), objField.strId
        elif objField.strKind == "number" and strWas:
            assert float(strIs) == pytest.approx(float(strWas)), objField.strId
        else:
            assert [strLine for strLine in strIs.split("\n") if strLine.strip()] == [
                strLine.strip() if "\n" in strWas else strLine for strLine in strWas.split("\n") if strLine.strip()
            ], objField.strId
    assert dicBack[catalog.MOST] == str(objGame.most)
    assert all(dicBack[f"${objPort.strRef}"] == str(words.port(objGame, objPort.strRef, {})) for objPort in objGame.ports)
