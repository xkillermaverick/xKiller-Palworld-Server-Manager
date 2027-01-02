"""Mods of a server: what lies in the folder its game reads them from, the loader they need, and where more come from.

A mod is a program, and it may do whatever the server may. So they only come from the app and not from the control
panel.
"""

from __future__ import annotations

import contextlib
import os
import shutil
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

from ..download import DownloadError
from ..files import read_json
from ..modstore.goods import Found
from ..tasks import Task
from . import loaders, sapp
from .catalog import Game
from .stores import OFF, Mod, Store
from .stores.modrinth import LOADERS, Modrinth
from .stores.thunder import PACKS, Thunder
from .stores.umod import Umod

# Where a game looks, and how the files end. For Minecraft it follows from who made its server.
_PLACES: Mapping[str, tuple[tuple[str, str], ...]] = {
    "minecraft-java": (("mods", ".jar"), ("plugins", ".jar")),
    "mohist": (("mods", ".jar"), ("plugins", ".jar")),
    "ketting": (("mods", ".jar"), ("plugins", ".jar")),
    "rust": (("carbon/plugins", ".cs"), ("oxide/plugins", ".cs")),
    "factorio": (("mods", ".zip"),),
    **dict.fromkeys(sapp.GAMES, (("sapp/lua", ".lua"),)),
    **dict.fromkeys(PACKS, (("BepInEx/plugins", ".dll"),)),
}
_PATCHES = "BepInEx/patchers"  # The second place of BepInEx, for the part of a mod that comes before the game.


class Mods:
    """The mods of one server."""

    def __init__(self, objGame: Game, pthRoot: Path, pthOwn: Path, fncChosen: Callable[[], Mapping[str, str]]) -> None:
        """``pthOwn`` keeps what an update replaced, and ``fncChosen`` gives what was chosen in the settings."""
        self._objGame, self.pthRoot, self.pthOwn, self._fncChosen = objGame, pthRoot, pthOwn, fncChosen

    # The folder

    @property
    def chosen(self) -> Mapping[str, str]:
        """What was chosen in the settings of the server."""
        return self._fncChosen()

    @property
    def game(self) -> str:
        """Which game it is."""
        return self._objGame.strId

    @property
    def _java(self) -> bool:
        """Says if this is the Minecraft that the app gets itself. One with a program of its own may be anything."""
        return self.game == "minecraft-java" and self.chosen.get("Jar", "") in ("", "server.jar")

    @property
    def maker(self) -> str:
        """Who made its server: paper, fabric, or nothing for the plain one, which takes no mods."""
        strMaker = self.chosen.get("Maker", "") if self._java else ""
        return strMaker if strMaker in LOADERS else ""

    @property
    def possible(self) -> bool:
        """Says if the app knows where mods of this game go."""
        return self.game in _PLACES

    @property
    def places(self) -> tuple[tuple[Path, str], ...]:
        """The folders and how their files end. Those of a loader that is not there are left out."""
        if self._java:
            tupAll: tuple[tuple[str, str], ...] = (("plugins" if self.maker == "paper" else "mods", ".jar"),)
            return tuple((self.pthRoot / strFolder, strEnd) for strFolder, strEnd in tupAll) if self.maker else ()
        tupAll = tuple((self.pthRoot / strFolder, strEnd) for strFolder, strEnd in _PLACES.get(self.game, ()))
        if self.game in sapp.GAMES:
            return tupAll if sapp.there(self.pthRoot) else ()
        return tuple(tupOne for tupOne in tupAll if tupOne[0].parent.is_dir())

    @property
    def missing(self) -> str:
        """What is missing before mods can come, or nothing."""
        if self._java:
            return "" if self.maker else "The plain server takes no mods. Choose Paper or Fabric under Settings."
        if self.places:
            return ""
        if loaders.offered(self.game):
            return "The server has no mod loader yet."
        if self.game in sapp.GAMES:
            return "Scripts need SAPP. Put it into the folder of the server first."
        return "The server has no mod loader yet. Put one into its folder first."

    # The loader

    @property
    def offered(self) -> tuple[str, ...]:
        """Which loaders the app can get for this server. None when it has one already, or needs none."""
        return () if self._java or self.places else loaders.offered(self.game)

    @property
    def loader(self) -> Mod | None:
        """The loader that is there and can be turned off, to see if a server runs without its mods."""
        return loaders.there(self.pthRoot, self.pthOwn)

    def get_loader(self, strName: str, objTask: Task) -> list[str]:
        """Gets a loader. The server has to be closed."""
        loaders.bring(strName, self.game, self.pthRoot, self.pthOwn, objTask)
        return [strName]

    @property
    def folder(self) -> Path | None:
        """Where a new one goes."""
        return self.places[0][0] if self.places else None

    def here(self) -> list[Mod]:
        """Every mod, those that are turned off too."""
        lstMods = []
        if self.game in sapp.GAMES:
            return self._scripts()
        for pthFolder, strEnd in self.places:
            for strOne in (strEnd, f"{strEnd}{OFF}"):
                for pthFile in pthFolder.glob(f"*{strOne}") if pthFolder.is_dir() else ():
                    with contextlib.suppress(OSError):
                        strName = pthFile.name.removesuffix(OFF).removesuffix(strEnd)
                        lstMods.append(Mod(strName, pthFile, strOne == strEnd, pthFile.stat().st_size))
            if self.game in PACKS and pthFolder.is_dir():
                lstMods += [objMod for pthOne in pthFolder.iterdir() if (objMod := self._whole(pthOne))]
        return sorted(lstMods, key=lambda objMod: objMod.strName.casefold())

    def _scripts(self) -> list[Mod]:
        """The scripts of SAPP. Being there is not enough, it has to be told to load each one."""
        setOn = sapp.loaded(self.pthRoot)
        return [
            Mod(pthFile.stem, pthFile, pthFile.stem.casefold() in setOn, pthFile.stat().st_size)
            for pthFolder, _strEnd in self.places
            for pthFile in sorted(pthFolder.glob("*.lua"), key=lambda pthOne: pthOne.name.casefold())
            if pthFile.stem != sapp.OWN
        ]

    def _whole(self, pthFolder: Path) -> Mod | None:
        """A mod with a folder of its own, or nothing when no part of it is a program."""
        lstParts = list(self._parts(pthFolder)) if pthFolder.is_dir() else []
        if not lstParts:
            return None
        varTold = read_json(pthFolder / "manifest.json")
        strVersion = str(varTold.get("version_number") or "") if isinstance(varTold, dict) else ""
        intSize = sum(pthOne.stat().st_size for pthOne in pthFolder.rglob("*") if pthOne.is_file())
        blnOn = any(pthOne.suffix != OFF for pthOne in lstParts)
        return Mod(pthFolder.name, pthFolder, blnOn, intSize, strVersion)

    def _parts(self, pthFolder: Path) -> Iterator[Path]:
        """The programs of a mod with a folder of its own, in both places where it may have one."""
        for pthPlace in (pthFolder, self.pthRoot / _PATCHES / pthFolder.name):
            for pthOne in sorted(pthPlace.rglob("*")) if pthPlace.is_dir() else ():
                if pthOne.name.casefold().removesuffix(OFF).endswith(".dll"):
                    yield pthOne

    def turn(self, objMod: Mod, blnOn: bool) -> None:
        """Turns one on or off by its name, as most mod managers do. It counts after the next start."""
        if self.game in sapp.GAMES:
            sapp.load(self.pthRoot, objMod.strName, blnOn)
            return
        for pthOne in list(self._parts(objMod.pthFile)) if objMod.pthFile.is_dir() else [objMod.pthFile]:
            pthNew = pthOne.with_name(f"{pthOne.name.removesuffix(OFF)}{'' if blnOn else OFF}")
            if pthNew != pthOne:
                os.replace(pthOne, pthNew)

    def delete(self, objMod: Mod) -> None:
        """Deletes one. Its settings stay."""
        if self.game in sapp.GAMES:
            sapp.load(self.pthRoot, objMod.strName, blnOn=False)
        if not objMod.pthFile.is_dir():
            objMod.pthFile.unlink()
            return
        for pthPlace in (self.pthRoot / _PATCHES / objMod.pthFile.name, objMod.pthFile):
            if pthPlace.is_dir():
                shutil.rmtree(pthPlace)

    def add(self, pthFile: Path) -> None:
        """Puts a file of the user into the folder. One with the same name is replaced, and kept beside."""
        for pthFolder, strEnd in self.places:
            if pthFile.suffix.casefold() == strEnd:
                pthFolder.mkdir(parents=True, exist_ok=True)
                self.keep(pthFolder / pthFile.name)
                shutil.copyfile(pthFile, pthFolder / pthFile.name)
                if self.game in sapp.GAMES:
                    sapp.load(self.pthRoot, pthFile.stem, blnOn=True)
                return
        raise DownloadError(f"A mod for this server ends with {' or '.join(strEnd for _pthFolder, strEnd in self.places)}.")

    def keep(self, pthOld: Path) -> None:
        """Moves a mod that is replaced out of the way, where somebody finds it again."""
        if pthOld.exists():
            pthKept = self.pthOwn / "mods" / pthOld.name
            pthKept.parent.mkdir(parents=True, exist_ok=True)
            if pthKept.is_dir():
                shutil.rmtree(pthKept)
            shutil.move(pthOld, pthKept)

    # The websites

    @property
    def store(self) -> Store | None:
        """Where more mods for this server come from."""
        if self.maker:
            return Modrinth(self)
        if self.game in PACKS:
            return Thunder(self)
        return Umod(self) if self.game == "rust" else None

    def _open_store(self) -> Store:
        """The website, when this server can take something from it."""
        objStore = self.store
        if self.missing or objStore is None:
            raise DownloadError(self.missing or "There is no website with mods for this game.")
        return objStore

    def find(self, strWords: str, intPage: int = 0) -> tuple[int, list[Found]]:
        """Looks for mods that run on this server."""
        return self._open_store().find(strWords, intPage)

    def get(self, strId: str, objTask: Task) -> list[str]:
        """Gets a mod and what it needs. Gives the names of what came."""
        return self._open_store().get(strId, objTask)

    def update(self, objTask: Task) -> list[str]:
        """Gets what is newer, the loader too. Gives the names of what came."""
        lstCame = self._open_store().update(objTask)
        if strNewer := loaders.newer(self.game, self.pthRoot, self.pthOwn):
            lstCame += self.get_loader(strNewer, objTask)
        return lstCame
