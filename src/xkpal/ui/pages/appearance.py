"""How the app looks."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..look.form import Appearance
from ..widgets import Page

if TYPE_CHECKING:
    from ..window import Window


class Look(Page):
    """The page with everything about the look of the app."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Appearance")
        self.add(Appearance(frmWindow))
        self.finish()


create = Look
