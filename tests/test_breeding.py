"""The breeding table and the way to a Pal."""

from __future__ import annotations

import hashlib

from xkpal.core.worlds.breeding import objBreeding
from xkpal.core.worlds.game import objGame


def test_table_is_whole() -> None:
    """The same 45,452 pairs that PalCalc works out, checked by their checksum."""
    lstPairs = objBreeding.lstPairs
    assert len(lstPairs) == 45_452
    # The same sum as in the tests of xKiller Command, whose code was compared with PalCalc's own table pair by pair.
    lstLines = sorted("|".join(sorted((objOne.strOne, objOne.strOther))) + "=" + objOne.strChild for objOne in lstPairs)
    assert hashlib.sha256("\n".join(lstLines).encode()).hexdigest()[:16] == "f356d3d1994b27db"


def test_every_pal_in_the_table_is_one_the_game_has() -> None:
    """No line without a name."""
    dicPals = {strId.lower() for strId in objGame.dicAll["pals"]}
    assert not [strId for strId in objBreeding.dicKnown if strId not in dicPals]


def test_special_pairs() -> None:
    """A pair with a child of its own, and one where it matters who is female."""
    assert [objOne.strChild for objOne in objBreeding.children("AmaterasuWolf", "BadCatgirl")] == ["AmaterasuWolf_Dark"]
    lstBoth = objBreeding.children("CatMage", "FoxMage")
    assert {(objOne.strOne, objOne.strChild) for objOne in lstBoth} == {
        ("CatMage", "CatMage_Fire"),
        ("FoxMage", "FoxMage_Dark"),
    }
    assert all(objOne.blnFemaleOne for objOne in lstBoth)
    assert objBreeding.children("amaterasuwolf", "badcatgirl"), "capitals do not count"


def test_way() -> None:
    """Every step only needs what is there, and the last one is the Pal that was asked for."""
    lstHave = ["SheepBall", "PinkCat", "ChickenPal", "Kitsunebi", "Garm"]
    lstWay = objBreeding.way(lstHave, "Anubis")
    assert lstWay
    setHave = set(lstHave)
    for objPair in lstWay:
        assert {objPair.strOne, objPair.strOther} <= setHave
        setHave.add(objPair.strChild)
    assert lstWay[-1].strChild == "Anubis"
    assert objBreeding.way(lstHave, "PinkCat") == []
    assert objBreeding.way([], "Anubis") is None
    # One that only comes from two of its own kind.
    lstAlone = [
        strId
        for strId in objBreeding.dicKnown.values()
        if all({objOne.strOne, objOne.strOther} == {strId} for objOne in objBreeding.parents(strId))
    ]
    assert lstAlone
    assert objBreeding.way(lstHave, lstAlone[0]) is None
