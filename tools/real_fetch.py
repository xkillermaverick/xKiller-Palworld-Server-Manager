"""Really fetches the servers of games that Steam does not have, and says which ones arrived complete.

    python tools/real_fetch.py <folder to work in> [--as win|lin] [id of a game ...]

Without a name it takes every game that is fetched with steps. Files that only an owner of a game gets from Steam are
left out, and nothing that was fetched is started.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from xkpal.core.games import catalog, fetch
from xkpal.core.tasks import Task

_STEAM = "left out"


def one(objGame: catalog.Game, pthWork: Path) -> str:
    """Fetches one server. Gives back what went wrong, or nothing."""
    pthRoot, lstOwners = pthWork / objGame.strId, []
    shutil.rmtree(pthRoot, ignore_errors=True)

    def owner(intApp: int, pthTo: Path, blnFree: bool) -> None:
        """Notes what would come from Steam, and puts something in its place."""
        lstOwners.append(f"{intApp}{' (free)' if blnFree else ''}")
        for objStep in objGame.steps:
            if objStep.strDo == "steam" and int(objStep.strFrom) == intApp:
                pthFile = pthTo / objStep.strSub / objStep.strName.replace("*", "x")
                pthFile.parent.mkdir(parents=True, exist_ok=True)
                pthFile.write_text(_STEAM, "utf-8")

    dicChosen = {objField.strId: objField.strDefault for objField in objGame.fields if objField.strDefault}
    try:
        fetch.Fetcher(objGame, pthRoot, dicChosen, Task(objGame.strName), pthWork / "7-zip", owner).run()
    except fetch.FetchError as excError:
        return str(excError)
    intFiles = sum(len(lstNames) for _, _, lstNames in os.walk(pthRoot))
    strMore = f", and from Steam {', '.join(lstOwners)}" if lstOwners else ""
    print(f"    {intFiles} files{strMore}")
    pthProgram = pthRoot / objGame.program
    # Java and .NET come for the computer this runs on, whatever the server is for.
    if pthProgram.is_file() or (objGame.program.startswith(("java/", "dotnet/")) and pthProgram.with_suffix("").is_file()):
        return ""
    lstFound = [str(pthOne.relative_to(pthRoot)) for pthOne in pthRoot.rglob("*") if pthOne.is_file()]

    def order(strOne: str) -> tuple[bool, int, str]:
        """Files of the same kind first, and those on top."""
        return Path(strOne).suffix != pthProgram.suffix, strOne.count(os.sep), strOne

    print("    There is:", *sorted(lstFound, key=order)[:40], sep="\n      ")
    return f"{objGame.program} is not there"


def main() -> int:
    """The whole way."""
    objWords = argparse.ArgumentParser(description=__doc__)
    objWords.add_argument("folder", type=Path)
    objWords.add_argument("--as", dest="system", choices=("win", "lin"), default="")
    objWords.add_argument("games", nargs="*")
    objAsked = objWords.parse_args()
    if objAsked.system:
        catalog.SYSTEM = objAsked.system
        catalog.WINDOWS = objAsked.system == "win"
    lstGames = [
        objGame
        for objGame in catalog.all_games()
        if objGame.installs and (objGame.strId in objAsked.games or (not objAsked.games and objGame.elsewhere))
    ]
    dicWrong = {}
    for objGame in lstGames:
        dblBegun = time.monotonic()
        print(f"== {objGame.strName} ({objGame.strId})", flush=True)
        if strWrong := one(objGame, objAsked.folder):
            dicWrong[objGame.strId] = strWrong
        print(f"    {strWrong or 'complete'}, {time.monotonic() - dblBegun:.0f} seconds", flush=True)
        shutil.rmtree(objAsked.folder / objGame.strId, ignore_errors=True)
    print(f"{len(lstGames) - len(dicWrong)} of {len(lstGames)} arrived complete.")
    for strId, strWrong in dicWrong.items():
        print(f"  {strId}: {strWrong}")
    return bool(dicWrong)


if __name__ == "__main__":
    sys.exit(main())
