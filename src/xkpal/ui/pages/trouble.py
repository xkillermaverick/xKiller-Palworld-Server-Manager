"""Shown in place of a page that does not work, so that the rest of the app can go on."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ...core.report import clean
from ..widgets import Group, Page, button, label

if TYPE_CHECKING:
    from ..window import Window


class Trouble(Page):
    """Says that a page could not be shown, and what can be done about it."""

    def __init__(self, frmWindow: Window, strTitle: str, excError: Exception) -> None:
        """Builds the page from the problem that kept the real one away."""
        super().__init__(strTitle)
        pnlWhy = Group("This page cannot be shown right now", "The rest of the app and your server are not affected.")
        lblWhy = label(clean(f"{type(excError).__name__}: {excError}"), "soft")
        pnlWhy.add(lblWhy)
        pnlWhy.add_row(
            button("Try again", frmWindow.reload, "primary"),
            button("Look for an update", lambda: frmWindow.open("updates")),
            button("Save a report", lambda: frmWindow.open("choices")),
        ).addStretch(1)
        self.add(pnlWhy)
        self.finish()
