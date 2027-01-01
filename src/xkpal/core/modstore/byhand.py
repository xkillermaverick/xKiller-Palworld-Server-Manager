"""How to put a mod in a server without this app, step by step, for people who want to do it themselves.

The places are the ones this app uses, so a mod that was installed by hand is found and can be turned on and off here.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ..addons import Addon
from ..layout import ServerLayout
from . import placing
from .goods import ModFile
from .placing import Home


@dataclass(frozen=True, slots=True)
class Step:
    """One thing to do. ``strPath`` is a folder or a line to copy, as seen from the folder of the server."""

    strWords: str
    strPath: str = ""
    strPage: str = ""


def _folder(objLayout: ServerLayout, enmHome: Home) -> str:
    """Where pieces of one kind go. A loader that is not there yet will be where its makers put it."""
    try:
        pthFolder = placing.folder(objLayout, enmHome)
    except ValueError:
        pthScripts = placing.script_folder(objLayout) or objLayout.binaries / "ue4ss" / "Mods"
        pthFolder = pthScripts if enmHome is Home.SCRIPT else pthScripts / "PalSchema" / "mods"
    return pthFolder.relative_to(objLayout.pthRoot).as_posix()


def _loader(objLayout: ServerLayout, objAddon: Addon) -> Step:
    """Getting a loader that the mod needs."""
    pthPlace: Path = objLayout.binaries
    if objAddon.strId == placing.SCHEMA:
        pthPlace = placing.script_folder(objLayout) or objLayout.binaries / "ue4ss" / "Mods"
    return Step(
        f"Download {objAddon.strName} and unpack it in this folder:",
        pthPlace.relative_to(objLayout.pthRoot).as_posix(),
        objAddon.strPage,
    )


def _places(objLayout: ServerLayout, objFile: ModFile | None, strMod: str) -> list[Step]:
    """Where the parts of the mod go. Without the names inside the file, it is said for each kind there can be."""
    objPlan = placing.sort_out(list(objFile.tupInside) if objFile is not None else [], strMod)
    if not objPlan.dicMoves:
        return [
            Step("Files that end with .pak go in this folder:", _folder(objLayout, Home.CONTENT)),
            Step("A folder with Scripts or dlls inside goes in this folder:", _folder(objLayout, Home.SCRIPT)),
        ]
    lstSteps = []
    for objPiece in objPlan.lstPieces:
        strFolder = _folder(objLayout, objPiece.enmHome)
        if objPiece.enmHome in (Home.CONTENT, Home.LOGIC):
            lstSteps.append(Step(f"Put every file named {objPiece.strName} in this folder:", strFolder))
            continue
        # Some packages have the folder of the mod inside. Others call it "mod", or only have what belongs in it.
        strBegin = f"{objPiece.strName}/"
        strInside = next(
            (
                PurePosixPath(strFile.removesuffix(strPlace.removeprefix(strBegin)).rstrip("/")).name
                for strFile, (enmHome, strPlace) in objPlan.dicMoves.items()
                if enmHome is objPiece.enmHome and strPlace.startswith(strBegin)
            ),
            "",
        )
        strWords = f"Put the folder {objPiece.strName} in this folder:"
        if not strInside:
            strWords = f"Make a folder named {objPiece.strName} in this folder, and put everything in it:"
        elif strInside != objPiece.strName:
            strWords = f"Rename the folder {strInside} to {objPiece.strName}, and put it in this folder:"
        lstSteps.append(Step(strWords, strFolder))
        if objPiece.enmHome is Home.SCRIPT:
            lstSteps.append(Step("Put an empty file in it that turns the mod on:", f"{objPiece.strName}/enabled.txt"))
        elif objPiece.enmHome is Home.WORKSHOP:
            lstSteps.append(Step("Write this line in Mods/PalModSettings.ini:", f"ActiveModList={objPiece.strName}"))
    return list(dict.fromkeys(lstSteps))


def players_own() -> ServerLayout:
    """The folders of the game itself, which has its mods in the same places. Nothing of it has to exist."""
    return ServerLayout(Path("game"), blnWindows=True)


def steps(
    objLayout: ServerLayout,
    objFile: ModFile | None,
    strMod: str,
    strSite: str,
    strPage: str,
    lstLoaders: Sequence[Addon],
    *,
    blnPlayer: bool = False,
) -> list[Step]:
    """Everything to do, in order. ``blnPlayer`` is for a mod that goes in the game of each player."""
    return [
        Step("Each player does this on their own PC. Close the game first." if blnPlayer else "Stop the server."),
        *(_loader(objLayout, objAddon) for objAddon in lstLoaders),
        Step(
            f"Download the mod from {strSite} and unpack it.",
            strPage=(objFile.strPage if objFile is not None else "") or strPage,
        ),
        *_places(objLayout, objFile, strMod),
        Step("Start the game." if blnPlayer else "Start the server."),
    ]
