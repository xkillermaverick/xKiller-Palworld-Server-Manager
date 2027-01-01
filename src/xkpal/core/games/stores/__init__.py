"""Where mods for the servers of other games come from: one file for each website."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ...modstore.goods import PAGE, Found
from ...tasks import Task

if TYPE_CHECKING:
    from ..mods import Mods

OFF = ".disabled"


@dataclass(frozen=True, slots=True)
class Mod:
    """A mod in the folder of a server: a file, or a folder of its own."""

    strName: str
    pthFile: Path
    blnOn: bool
    intSize: int
    strVersion: str = ""


class Store:
    """A website with mods, for one server."""

    strName = ""
    intPage = PAGE  # How many it shows at once.

    def __init__(self, objMods: Mods) -> None:
        """Works in the folder of this server."""
        self.objMods = objMods

    def find(self, strWords: str, intPage: int = 0) -> tuple[int, list[Found]]:
        """Looks for mods that run on this server. Gives how many there are, and one page of them."""
        raise NotImplementedError

    def get(self, strId: str, objTask: Task) -> list[str]:
        """Gets a mod and what it needs. Gives the names of what came."""
        raise NotImplementedError

    def update(self, objTask: Task) -> list[str]:
        """Gets the newest version of what came from here. Gives the names of what came."""
        raise NotImplementedError
