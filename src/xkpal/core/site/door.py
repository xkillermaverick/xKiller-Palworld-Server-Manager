"""The control panel that other windows of this app use: only on this computer, with one key and no accounts."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..access import ALL, Person
from ..settings import SiteSettings
from .acting import Acting
from .host import Host
from .managers import OneKey
from .people import Member

if TYPE_CHECKING:
    from ..engine import Engine


class DoorHost(Host):
    """A site without accounts. Whoever has the key is the user of this computer, and may do everything."""

    def __init__(self, objEngine: Engine) -> None:
        """Makes a key for this time only."""
        self._objOptions = SiteSettings(strReach="here", intPort=0, blnSecure=False, blnManagers=True)
        super().__init__(objEngine, "door")
        self.objManagers: OneKey = OneKey()

    @property
    def options(self) -> SiteSettings:
        """Its own choices, whatever the user chose for the real site."""
        return self._objOptions

    def person(self, objMember: Member) -> Person:
        """The user in another window, or somebody that window asks for."""
        if isinstance(objMember, Acting):
            setAll = frozenset(ALL if objMember.objBehind.strRole else ())
            return Person(objMember.strName, setAll & objMember.setOnly, objMember.intPlayers)
        return Person("You, in another window", frozenset(ALL if objMember.strRole else ()))
