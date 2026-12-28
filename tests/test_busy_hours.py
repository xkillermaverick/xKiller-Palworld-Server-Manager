"""When people play, and which hour is the best one for a restart."""

from __future__ import annotations

from datetime import datetime

from xkpal.core import busyhours
from xkpal.core.busyhours import HOURS, SLOTS, BusyHours

MONDAY = datetime(2026, 12, 21).timestamp()


def _filled(fncPlayers, intDays=7):
    """A week in which every hour had this many players."""
    objHours = BusyHours()
    for intMinute in range(intDays * HOURS * 60):
        objHours.note(MONDAY + intMinute * 60, fncPlayers(intMinute // 60 % 24))
    return objHours


def test_it_knows_the_busy_hour_and_the_quiet_one():
    objHours = _filled(lambda intHour: 0 if 2 <= intHour <= 8 else 12 if intHour == 20 else 4)
    lstUsual = objHours.usual()
    assert len(lstUsual) == SLOTS
    assert lstUsual[20] > 11 and round(lstUsual[24 + 20]) == 12
    assert objHours.quiet() == 5


def test_a_gap_and_a_first_look_count_for_nothing():
    objHours = BusyHours()
    objHours.note(MONDAY, 5)
    objHours.note(MONDAY + 4000, 5)
    assert sum(objHours.lstSeen) == 0
    assert objHours.quiet() is None
    assert set(objHours.usual()) == {None}


def test_new_habits_win_after_some_weeks():
    objHours = _filled(lambda _intHour: 10)
    dblLater = MONDAY + 8 * busyhours.WEEK
    for intMinute in range(24 * 60 * 7):
        objHours.note(dblLater + intMinute * 60, 0)
    assert objHours.by_hour()[12] < 3


def test_it_is_kept_and_a_damaged_file_starts_anew(tmp_path):
    objHours = _filled(lambda intHour: intHour)
    objHours.save(tmp_path / "hours.json")
    objAgain = busyhours.read(tmp_path / "hours.json")
    assert objAgain.usual()[13] == objHours.usual()[13]
    (tmp_path / "hours.json").write_text('{"seen": [1], "played": "x", "faded": 1}')
    assert busyhours.read(tmp_path / "hours.json").lstSeen == [0.0] * SLOTS
