"""Who is signed in with an xKiller account: the picture, the rank, since when, and the badges from the website."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..core import language, text
from ..core.language import Name, shown
from ..core.settings import BadgeSettings, StandingSettings
from .faces import Face
from .flow import Flow
from .widgets import Broad, Icon, clear, label

# The sign of each rank, from Core to Apex.
RANKS = (("user", "gray"), ("star", "blue"), ("gem", "purple"), ("crown", "orange"))
# What the website calls a sign, and the icon for it here. One that is not in this list yet shows the trophy.
SIGNS = {
    "chat": "message-circle",
    "check": "circle-check",
    "heart": "heart",
    "people": "users",
    "shield": "shield-check",
    "calendar": "calendar",
    "note": "scroll-text",
    "wrench": "hammer",
    "star": "star",
    "crown": "crown",
    "gem": "gem",
    "flame": "flame",
    "game": "gamepad-2",
    "gift": "gift",
    "zap": "zap",
    "server": "server",
    "globe": "globe",
}
_PLACES = {"es": 1, "es-419": 1, "ja": 2}


def words(lstWords: list[str]) -> str:
    """The one of the website's three languages that fits the window."""
    intPlace = _PLACES.get(language.current(), 0)
    return lstWords[intPlace] if intPlace < len(lstWords) else ""


class Medal(QWidget):
    """A sign with a name beside it, and how it is earned when the pointer rests on it."""

    def __init__(self, strIcon: str, strShade: str, strName: str, strHow: str = "") -> None:
        """One badge, or the rank."""
        super().__init__()
        layRow = QHBoxLayout(self)
        layRow.setContentsMargins(0, 0, 0, 0)
        layRow.setSpacing(7)
        layRow.addWidget(Icon(strIcon, strShade, 18))
        layRow.addWidget(label(Name(strName), "name", blnWrap=False))
        self.setToolTip(strHow)
        self.setAccessibleName(f"{strName}. {strHow}" if strHow else strName)


class AccountCard(Broad):
    """The account as others see it on the website."""

    def __init__(self) -> None:
        """Starts empty. ``show_account`` fills it in."""
        super().__init__()
        layAll = QVBoxLayout(self)
        layAll.setContentsMargins(0, 2, 0, 2)
        layAll.setSpacing(14)
        self.wgtFace = Face(intSize=56)
        self.lblName, self.lblSince = label("", "reading"), label("", "soft")
        self.layRank = QHBoxLayout()
        layWords = QVBoxLayout()
        layWords.setSpacing(2)
        for varOne in (self.lblName, self.layRank, self.lblSince):
            layWords.addLayout(varOne) if isinstance(varOne, QHBoxLayout) else layWords.addWidget(varOne)
        layTop = QHBoxLayout()
        layTop.setSpacing(16)
        layTop.addWidget(self.wgtFace)
        layTop.addLayout(layWords, 1)
        layAll.addLayout(layTop)
        self.wgtBadges = QWidget()
        self.layBadges = Flow(self.wgtBadges, 18)
        self.layBadges.setContentsMargins(0, 0, 0, 0)
        layAll.addWidget(self.wgtBadges)
        self._varShown: object = None

    def show_account(self, objSaid: StandingSettings, pthFace: Path | None) -> None:
        """Shows who it is. Nothing is built again while it is still the same."""
        varNow = (objSaid.strAccount, objSaid.intLevel, objSaid.strRank, objSaid.dblSince, pthFace, list(objSaid.lstBadges))
        if varNow == self._varShown:
            return
        self._varShown = varNow
        self.setVisible(bool(objSaid.strAccount))
        self.lblName.setText(objSaid.strAccount)
        self.wgtFace.show_player(objSaid.strAccount, objSaid.strAccount)
        self.wgtFace.show_picture(QImage(str(pthFace)) if pthFace else QImage())
        clear(self.layRank)
        if objSaid.strRank:
            self.layRank.addWidget(Medal(*RANKS[max(0, min(objSaid.intLevel, len(RANKS)) - 1)], objSaid.strRank))
            self.layRank.addStretch(1)
        self.lblSince.setText(shown(f"Member since {text.date(objSaid.dblSince)}"))
        self.lblSince.setVisible(objSaid.dblSince > 0)
        clear(self.layBadges)
        for objBadge in objSaid.lstBadges:
            self.layBadges.addWidget(self._badge(objBadge))
        self.wgtBadges.setVisible(bool(objSaid.lstBadges))

    def _badge(self, objBadge: BadgeSettings) -> Medal:
        """One badge in the language of the window."""
        return Medal(SIGNS.get(objBadge.strSign, "trophy"), "ink", words(objBadge.lstName), words(objBadge.lstHow))
