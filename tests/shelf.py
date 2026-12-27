"""A website with one mod, for tests, and files that look like mods."""

from __future__ import annotations

import zipfile
from pathlib import Path

from xkpal.core.layout import ServerLayout
from xkpal.core.modstore.goods import Details, Found, Have, ModFile, Need, Source, Wish


def zipped(pthFile: Path, dicFiles: dict[str, str]) -> Path:
    """Makes a zip with these files."""
    with zipfile.ZipFile(pthFile, "w") as filZip:
        for strName, strText in dicFiles.items():
            filZip.writestr(strName, strText)
    return pthFile


def loaders(objLayout: ServerLayout) -> Path:
    """Puts stand-ins for UE4SS and PalSchema on the server, and returns the folder for script mods."""
    pthMods = objLayout.binaries / "ue4ss" / "Mods"
    (pthMods / "PalSchema" / "dlls").mkdir(parents=True)
    (pthMods.parent / "UE4SS.dll").touch()
    (pthMods / "PalSchema" / "dlls" / "main.dll").touch()
    return pthMods


class Shelf(Source):
    """A website with one mod, which gets a new version when a test says so."""

    strId, strName, strHelp, strSite = "thunderstore", "Shelf", "", ""

    def __init__(self) -> None:
        """Starts with the first version."""
        self.strVersion = "1.0"
        self.lstAsked: list[Have] = []

    def find(self, objWish: Wish) -> tuple[int, list[Found]]:
        """The one mod there is."""
        return 1, [Found(self.strId, "me-speed", "Speed", strVersion=self.strVersion, strSummary=objWish.strWords)]

    def file(self) -> ModFile:
        """The newest file."""
        return ModFile(
            f"speed-{self.strVersion}",
            "Speed",
            self.strVersion,
            strAddress="https://shelf.invalid/speed.zip",
            tupInside=("Speed/Scripts/main.lua",),
        )

    def details(self, objFound: Found) -> Details:
        """Its page."""
        return Details(objFound, "Fast.", [self.file()], [Need("UE4SS")])

    def categories(self) -> list[str]:
        """No groups."""
        return []

    def newer(self, lstHave: list[Have]) -> dict[str, ModFile]:
        """The newest file for whoever has another one."""
        self.lstAsked += lstHave
        return {objHave.strId: self.file() for objHave in lstHave if objHave.strFile != f"speed-{self.strVersion}"}
