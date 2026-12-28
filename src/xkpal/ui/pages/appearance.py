"""How the app looks. Every change shows at once, and every one can be undone."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QHBoxLayout, QMenu, QWidget

from ...core import lookfile
from ...core.language import shown
from ..look.controls import Glyph
from ..look.ground import Ground, Through
from ..look.outline import Corners, Details, Style
from ..look.places import CardOrder, PageOrder
from ..look.sharing import open_look, save_look
from ..look.tones import OwnColors, Tones
from ..widgets import Page, Pane, Panes, Tabs, button, row

if TYPE_CHECKING:
    from ..window import Window

# The tabs, each with the part of the look it is about.
TABS = (
    ("Colors", lookfile.COLORS),
    ("Shapes", lookfile.SHAPES),
    ("Background", lookfile.BACKGROUND),
    ("Pages", lookfile.ARRANGEMENT),
)


class Look(Page):
    """The page with everything about the look of the app."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the tabs, and the steps back beside them."""
        super().__init__("Appearance")
        self.objDesk = frmWindow.objDesk
        self.wgtTabs = Tabs([strName for strName, _strPart in TABS])
        self.btnBack = Glyph("undo-2", "Undo", lambda: self.objDesk.step(True))
        self.btnForward = Glyph("redo-2", "Redo", lambda: self.objDesk.step(False))
        self.btnMore = button("More")
        self.mnuMore = QMenu(self.btnMore)
        self.mnuMore.aboutToShow.connect(self._fill)
        self.btnMore.setMenu(self.mnuMore)
        wgtTools = QWidget()
        layTools = QHBoxLayout(wgtTools)
        layTools.setContentsMargins(0, 0, 0, 0)
        layTools.setSpacing(4)
        for wgtOne in (self.btnBack, self.btnForward, self.btnMore):
            layTools.addWidget(wgtOne)
        self.layBody.addLayout(row(self.wgtTabs, 1, wgtTools))
        self.wgtPanes = Panes(
            self.wgtTabs,
            [
                self._column(Tones, OwnColors),
                self._column(Style, Corners, Details),
                self._column(Ground, Through),
                self._column(lambda objDesk: PageOrder(objDesk, "Pages"), lambda objDesk: CardOrder(objDesk, "Dashboard")),
            ],
        )
        self.add(self.wgtPanes)
        self.finish()
        self.objDesk.sigChanged.connect(self._follow)
        self._follow()

    def _column(self, *tupForms: Callable[..., QWidget]) -> Callable[[Pane], None]:
        """Puts groups under each other in one tab."""

        def build(wgtPane: Pane) -> None:
            """Fills the tab."""
            wgtPane.layColumn.setSpacing(24)
            for typForm in tupForms:
                wgtPane.layColumn.addWidget(typForm(self.objDesk))

        return build

    def _follow(self) -> None:
        """Says if there is a step back."""
        self.btnBack.setEnabled(self.objDesk.objHistory.can_undo)
        self.btnForward.setEnabled(self.objDesk.objHistory.can_redo)

    def _fill(self) -> None:
        """What can be done with the whole look, and with the tab that is open."""
        self.mnuMore.clear()
        self.mnuMore.addAction(shown("Open look"), lambda: open_look(self.objDesk))
        self.mnuMore.addAction(shown("Save look"), lambda: save_look(self.objDesk))
        self.mnuMore.addSeparator()
        strName, strPart = TABS[self.wgtTabs.intChosen]
        self.mnuMore.addAction(shown(f"Reset {strName.lower()}"), lambda: self.objDesk.reset(strPart))
        self.mnuMore.addAction(shown("Reset everything"), lambda: self.objDesk.reset(*lookfile.PARTS))

    def show_detail(self, strName: str) -> None:
        """The menu of the list at the side leads straight to the pages."""
        if strName == "Arrange":
            self.wgtTabs.pick(len(TABS) - 1)
            return
        super().show_detail(strName)


create = Look
