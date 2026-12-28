"""Tables that a spreadsheet can open."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path

from .files import write_atomic


def cell(varValue: object) -> object:
    """A text no spreadsheet takes for a formula. Players choose their own names, so that has to be ruled out."""
    blnRisky = isinstance(varValue, str) and varValue[:1] in tuple("=+-@\t\r")
    return f"'{varValue}" if blnRisky else varValue


def moment(dblAt: float) -> str:
    """A time that every spreadsheet understands, whatever the language."""
    return datetime.fromtimestamp(dblAt).isoformat(" ", "seconds") if dblAt else ""


def write_sheet(pthTarget: Path, tupHeads: Sequence[str], lstRows: Iterable[Sequence[object]]) -> None:
    """Writes the rows below their heads."""
    filTable = io.StringIO()
    objTable = csv.writer(filTable)
    objTable.writerow(tupHeads)
    objTable.writerows([cell(varValue) for varValue in tupRow] for tupRow in lstRows)
    # The mark at the start tells Excel that the names are in UTF-8.
    write_atomic(pthTarget, filTable.getvalue().encode("utf-8-sig"))
