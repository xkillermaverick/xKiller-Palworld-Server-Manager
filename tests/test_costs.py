"""What each server costs and earns: the sharing, and the window."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from conftest import spin, words
from xkpal.core.linked.book import Book
from xkpal.core.linked.costs import Costs, Use, shares, used


def _rows(*tupAll: tuple[float, float, float, int]) -> list[list[float]]:
    """Rows of a graph: when, processor, memory, and a 1 after a pause."""
    return [[dblAt, dblCpu, dblMemory, 0, 60, intPause] for dblAt, dblCpu, dblMemory, intPause in tupAll]


def test_time_it_was_off_counts_as_nothing() -> None:
    """On for two of four hours means half of what it used while it ran."""
    lstRows = _rows((0, 40, 800, 0), (3600, 40, 800, 0), (10800, 40, 800, 1), (14400, 40, 800, 0))
    objUse = used("a", "A", "", lstRows, 14400)
    assert (objUse.dblCpu, objUse.dblMemory) == (20, 400)
    for varWrong in (None, [], [["x"]], [[1, 2]], ConnectionError()):
        assert used("a", "A", "", varWrong, 14400).dblMemory == 0


def test_servers_share_their_computer() -> None:
    """Half by the processor and half by the memory. Another computer has costs of its own."""
    objCosts = Costs(dblPower=0.2, dicRents={"": 40.0, "10.0.0.5": 9.0}, dicWatts={"": 100.0})
    assert objCosts.month("") == pytest.approx(40 + 73 * 0.2)
    lstUse = [Use("a", "A", "", 30, 100), Use("b", "B", "", 10, 300), Use("c", "C", "10.0.0.5"), Use("d", "D", "10.0.0.5")]
    dicCosts = shares(lstUse, objCosts)
    assert dicCosts["a"] == pytest.approx(objCosts.month("") / 2) and dicCosts["c"] == 4.5
    assert sum(dicCosts.values()) == pytest.approx(objCosts.month("") + 9)
    assert shares([], objCosts) == {}


def test_the_window(window: Any, tmp_path: Path) -> None:
    """What is typed is kept, and the rest is worked out at once."""
    from xkpal.ui.costs import CostsWindow

    class Part:
        """A page with one server."""

        objBook = Book(tmp_path / "servers.json", window.objEngine.objSecrets)

        def used(self) -> list[Use]:
            """What it used."""
            return [Use("a", "Attic", "", 12, 5 * 1024**3)]

    frmCosts = CostsWindow(window, Part())
    spin(lambda: "Attic" in words(frmCosts))
    for strName, dblIs in (("Price of Attic", 15), ("Rent", 10), ("Price of a kilowatt-hour", 0.1), ("Watts it draws", 10)):
        next(
            numOne
            for numOne in frmCosts.findChildren(type(frmCosts._field("", 0, print)))
            if numOne.accessibleName() == strName
        ).setValue(dblIs)
    assert "$10.73" in words(frmCosts) and "+$4.27" in words(frmCosts)
    assert Book(tmp_path / "servers.json", window.objEngine.objSecrets).costs.dicPrices == {"a": 15}
    frmCosts.close()
