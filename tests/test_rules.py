"""The rules for players: what counts as breaking one, and what then happens."""

from __future__ import annotations

import json
import time
from dataclasses import replace

import pytest

from conftest import MAVERICK, Bench, spin, until, words
from xkpal.core.events import Kind
from xkpal.core.rest import Player
from xkpal.core.rules.conduct import ROW, Conduct
from xkpal.core.rules.words import in_message, in_name

BOB = Player("Bob", "steam_7")
STRANGER = MAVERICK | {"name": "Bad Gremlin", "userId": "steam_2", "level": 12, "ip": "203.0.113.9"}


# Words


@pytest.mark.parametrize(
    ("strName", "blnFound"),
    [
        ("Gremlin", True),
        ("xXgremlinXx", True),
        ("G r e m l i n", True),
        ("g.r.e.m.l.i.n", True),
        ("Gr3ml1n", True),
        ("Grémlin", True),
        ("Gremory", False),
        ("", False),
    ],
)
def test_names_are_found_however_they_are_written(strName: str, blnFound: bool) -> None:
    """Signs, accents and numbers in place of letters do not hide a name."""
    assert (in_name(strName, ["other", "Gremlin"]) == "Gremlin") is blnFound


@pytest.mark.parametrize(
    ("strText", "strFound"),
    [
        ("you are BAD!", "bad"),
        ("b@d idea", "bad"),
        ("b a d", "bad"),
        ("baaaad", "bad"),
        ("a badge of honour", ""),
        ("cheating again", "cheat*"),
        ("buy my gold now", "my gold"),
        ("my old gold", ""),
        ("", ""),
        ("???", ""),
    ],
)
def test_only_whole_words_count_in_messages(strText: str, strFound: str) -> None:
    """A short word inside a harmless one is no reason to warn anybody."""
    assert in_message(strText, ["bad", "cheat*", "my gold", "  ", "!"]) == strFound


# Conduct


def test_one_jump_is_travel_and_a_row_of_them_is_not() -> None:
    """Fast travel is a single jump. Somebody who jumps at every look is told once."""
    objConduct = Conduct()
    lstFast = []
    for intLook in range(ROW + 3):
        objNow = replace(BOB, dblX=intLook * 100_000.0)
        objConduct.look([objNow], 100.0 + intLook * 3)
        lstFast.append(objConduct.too_fast(objNow, 120))
    assert lstFast.index(True) == ROW and sum(lstFast) == 1

    objConduct = Conduct()
    for intLook, dblX in enumerate((0, 0, 500_000, 500_000, 500_100, 0, 0)):
        objNow = replace(BOB, dblX=float(dblX))
        objConduct.look([objNow], 100.0 + intLook * 3)
        assert not objConduct.too_fast(objNow, 120)


def test_a_pause_between_two_looks_is_no_speed() -> None:
    """While the server did not answer, a player can have gone anywhere."""
    objConduct = Conduct()
    for intLook in range(8):
        objNow = replace(BOB, dblX=intLook * 1_000_000.0)
        objConduct.look([objNow], intLook * 60.0)
        assert not objConduct.too_fast(objNow, 120)


def test_who_writes_or_moves_is_not_away() -> None:
    """The time counts from the last step or the last message, and starts again after leaving."""
    objConduct = Conduct()
    objConduct.look([BOB], 0)
    objConduct.look([BOB], 600)
    assert objConduct.away(BOB, 600) == 600
    objConduct.said(BOB, "hello", 700)
    assert objConduct.away(BOB, 800) == 100
    objConduct.look([replace(BOB, dblX=400.0)], 900)
    assert objConduct.away(BOB, 900) == 0
    objConduct.look([], 1000)
    objConduct.look([BOB], 2000)
    assert objConduct.away(BOB, 2000) == 0


def test_too_many_messages() -> None:
    """More than allowed in the time, or the same three times. Afterwards the count begins again."""
    objConduct = Conduct()
    objConduct.look([BOB], 0)
    for intNumber in range(5):
        objConduct.said(BOB, f"message {intNumber}", intNumber)
    assert objConduct.floods(BOB, 5, 10, 5) == ""
    objConduct.said(BOB, "one more", 5)
    assert "6 messages in 10 seconds" in objConduct.floods(BOB, 5, 10, 5)
    assert objConduct.floods(BOB, 5, 10, 5) == ""
    for _ in range(3):
        objConduct.said(BOB, "Buy  now", 6)
    assert "same" in objConduct.floods(BOB, 5, 10, 6)
    assert objConduct.floods(replace(BOB, strUserId="unknown"), 1, 10, 6) == ""


# With a server


def begin(bench: Bench, *lstPlayers: dict) -> list[str]:
    """Starts the server with these players and turns on the rules. Returns what is said in the game."""
    (bench.pthRoot / "players.json").write_text(json.dumps([MAVERICK, *lstPlayers]))
    bench.up()
    lstSaid: list[str] = []
    bench.objEngine.say = lstSaid.append  # ty: ignore
    bench.enable("player_rules")
    until(lambda: bench.objEngine.objFeatures.get("player_rules") is not None)
    until(lambda: bench.objEngine.objSnapshot.tupPlayers)
    return lstSaid


def type_in(bench: Bench, strName: str, strText: str) -> None:
    """Writes a line of the chat the way the server does."""
    with bench.objEngine.objProcess.pthLogFile.open("a", encoding="utf-8") as filLog:
        filLog.write(f"[2026-12-27 01:02:03] [CHAT] <{strName}> {strText}\n")


def told(bench: Bench) -> list[str]:
    """What the owner was told about broken rules."""
    return [
        f"{objEvent.strTitle}. {objEvent.strDetail}" for objEvent in bench.lstEvents if objEvent.strKind == Kind.PLAYER_RULE
    ]


def names(bench: Bench) -> list[str]:
    """Who is playing."""
    return [objPlayer.strName for objPlayer in bench.objEngine.objSnapshot.tupPlayers or ()]


def test_nothing_happens_to_anybody_until_a_rule_is_set(bench: Bench) -> None:
    """The feature alone, with its usual settings, leaves everybody alone."""
    lstSaid = begin(bench, STRANGER)
    type_in(bench, "Bad Gremlin", "bad bad bad")
    time.sleep(1.5)
    assert not told(bench) and not lstSaid and len(names(bench)) == 2


def test_a_name_from_the_list_is_kicked(bench: Bench) -> None:
    """The reason is told without the entry of the list, and the event says what asked for it."""
    objRules = bench.objEngine.settings.objRules
    objRules.lstNames, objRules.strNamesThen = ["gremlin"], "kick"
    begin(bench, STRANGER)
    until(lambda: names(bench) == ["Maverick"])
    until(lambda: any(objEvent.strBy == "Player rules" for objEvent in bench.lstEvents))
    objEvent = next(objEvent for objEvent in bench.lstEvents if objEvent.strBy == "Player rules")
    assert objEvent.strKind == Kind.PLAYER_MODERATED and "Bad Gremlin" in objEvent.strTitle


def test_the_team_is_left_alone_and_others_are_only_reported(bench: Bench) -> None:
    """Reported once, not at every look, and with the entry that fits."""
    objRules = bench.objEngine.settings.objRules
    objRules.lstNames, objRules.strNamesThen = ["gremlin", "maverick"], "tell"
    bench.objEngine.settings.objChat.dicPeople["steam_1"] = "owner"
    begin(bench, STRANGER)
    until(lambda: told(bench))
    time.sleep(1.5)
    assert len(told(bench)) == 1 and 'From your list: "gremlin"' in told(bench)[0]
    assert len(names(bench)) == 2


def test_warnings_for_words_end_in_a_kick(bench: Bench) -> None:
    """Two warnings are allowed here, so the third word is one too many."""
    objRules = bench.objEngine.settings.objRules
    objRules.lstWords, objRules.strWordsThen, objRules.intWarnings = ["bad"], "warn", 2
    lstSaid = begin(bench, STRANGER)
    time.sleep(1)
    for intNumber in (1, 2):
        type_in(bench, "Bad Gremlin", f"bad {intNumber}")
        until(lambda intNumber=intNumber: len(lstSaid) == intNumber)
    assert "please stop" in lstSaid[0] and "Bad Gremlin" in lstSaid[0]
    type_in(bench, "Bad Gremlin", "bad again")
    until(lambda: names(bench) == ["Maverick"])
    assert len(lstSaid) == 2


def test_a_level_the_game_does_not_have_is_banned_for_a_while(bench: Bench) -> None:
    """The ban runs out by itself after the time from the settings."""
    objRules = bench.objEngine.settings.objRules
    objRules.blnValues, objRules.strValuesThen, objRules.dblBanHours = True, "ban", 2.0
    begin(bench, STRANGER | {"level": 255})
    until(lambda: names(bench) == ["Maverick"])
    until(lambda: any("banned" in strTitle for strTitle in bench.titles()))
    assert "steam_2" in (bench.pthRoot / "Pal/Saved/SaveGames/banlist.txt").read_text()


def test_two_from_one_connection_and_one_id_twice(bench: Bench) -> None:
    """The last who came answers for the connection. A copied ID is reported without blaming one of them."""
    bench.objEngine.settings.objRules.intPerAddress = 1
    begin(bench, STRANGER, MAVERICK | {"name": "Copy", "ip": "203.0.113.10"})
    until(lambda: len(told(bench)) == 2)
    assert any("player number 2" in strOne and "Bad Gremlin" in strOne for strOne in told(bench))
    assert any("Maverick and Copy are online with the same ID" in strOne for strOne in told(bench))


def test_the_tab_changes_the_rules(bench: Bench, window) -> None:
    """Lists and answers are kept, and what happened is shown."""
    from PySide6.QtWidgets import QComboBox, QLineEdit, QPushButton

    bench.enable("player_rules")
    window.open("protection:Player rules")
    pnlRules = window.page.pnlRules
    spin(lambda: "No rule was broken" in words(pnlRules))
    btnMore = next(btnOne for btnOne in pnlRules.findChildren(QPushButton) if btnOne.text() == "Add a name")
    btnMore.click()
    txtName = next(txtOne for txtOne in pnlRules.findChildren(QLineEdit) if txtOne.accessibleName() == "Part of a name")
    txtName.setText("Gremlin")
    txtName.editingFinished.emit()
    assert bench.objEngine.settings.objRules.lstNames == ["Gremlin"]
    cboNames = next(
        cboOne for cboOne in pnlRules.findChildren(QComboBox) if cboOne.accessibleName() == "Names you do not want"
    )
    cboNames.setCurrentIndex(cboNames.findText("Ban for a while"))
    assert bench.objEngine.settings.objRules.strNamesThen == "ban"
    assert cboNames.findText("Warn the player") < 0
    bench.objEngine.announce_event(Kind.PLAYER_RULE, "Bob wrote something", "The player was warned.")

    def shown() -> bool:
        """Says if the event is on the tab."""
        pnlRules.show_news()
        return "Bob wrote something" in words(pnlRules)

    spin(shown)
