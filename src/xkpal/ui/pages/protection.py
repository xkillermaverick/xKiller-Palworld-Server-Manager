"""Protection: what looks like an attack, the rules for players, and the virus scanners."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..playerrules import PlayerRules
from ..scanners import Scanners
from ..watching import Watching
from ..widgets import Page, Pane, Panes, Tabs

if TYPE_CHECKING:
    from ..window import Window

TABS = ("Watch", "Player rules", "Virus scanners")


class Protection(Page):
    """The page with everything that keeps the server safe, one tab for each part."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Protection")
        self.frmWindow = frmWindow
        self.wgtTabs = Tabs(list(TABS))
        self.add(self.wgtTabs)
        self.layBody.addWidget(Panes(self.wgtTabs, (self._watch, self._rules, self._scanners)), 1)
        self.wgtTabs.sigChosen.connect(lambda _intIndex: self.refresh())

    def _watch(self, wgtPane: Pane) -> None:
        """What looks like an attack or a break-in."""
        self.pnlWatch = Watching(self.frmWindow)
        wgtPane.layColumn.addWidget(self.pnlWatch)

    def _rules(self, wgtPane: Pane) -> None:
        """What players may not do."""
        self.pnlRules = PlayerRules(self.frmWindow)
        wgtPane.layColumn.addWidget(self.pnlRules)

    def _scanners(self, wgtPane: Pane) -> None:
        """The virus scanners."""
        self.pnlScanners = Scanners(self.frmWindow)
        wgtPane.layColumn.addWidget(self.pnlScanners)

    def show_detail(self, strName: str) -> None:
        """Opens the tab with this name, or the one that has what was searched for."""
        dicWords = {"Player rules": 1, "Virus scanners": 2, "Virus scanner": 2}
        self.wgtTabs.pick(dicWords.get(strName, 0))

    def shown(self) -> None:
        """The page is seen."""
        self.refresh()

    def refresh(self) -> None:
        """A new state of the server arrived. Only the open tab looks at it."""
        (self.pnlWatch, self.pnlRules, self.pnlScanners)[self.wgtTabs.current].show_news()


create = Protection
