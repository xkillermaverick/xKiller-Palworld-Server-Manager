"""Lets the newest real server load worlds of an older Palworld and save them, to see today's format with people in it.

Run it with: python tools/real_world.py <folder to work in>. It downloads about 5 GB, so it is run at GitHub. The worlds
are test worlds other projects published. They are fetched when needed and are not part of this app.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
import urllib.request
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from realbench import RealBench

from xkpal.core import saves
from xkpal.core.worlds.savefile import open_file

# A project, the exact state of it, and the folder of a world in it.
WORLDS = (
    ("oMaN-Rod/palstudio", "5640d560e81878210a58692e0a75fa63162da58a", "tests/fixtures/saves/v1_relics"),
    ("oMaN-Rod/palstudio", "5640d560e81878210a58692e0a75fa63162da58a", "tests/fixtures/saves/v1_stats"),
    (
        "KrisCris/Palworld-Pal-Editor",
        "1b400624d25259b2b6b51b52b9eb359b231128d1",
        "tests/saves/1.0/AF518B19A47340B8A55BC58137981393",
    ),
)


def ask(strUrl: str) -> bytes:
    """Reads a page or a file."""
    with urllib.request.urlopen(urllib.request.Request(strUrl, headers={"User-Agent": "xkpal"}), timeout=60) as varAnswer:
        return varAnswer.read()


def fetch(strProject: str, strState: str, strFolder: str, pthTo: Path) -> None:
    """Gets one world, without its own rules, which would overrule the server's settings."""
    dicTree = json.loads(ask(f"https://api.github.com/repos/{strProject}/git/trees/{strState}?recursive=1"))
    for dicFile in dicTree["tree"]:
        pthInside = PurePosixPath(dicFile["path"])
        if dicFile["type"] != "blob" or not pthInside.is_relative_to(strFolder) or pthInside.name == "WorldOption.sav":
            continue
        pthFile = pthTo / pthInside.relative_to(strFolder)
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        strUrl = f"https://raw.githubusercontent.com/{strProject}/{strState}/{quote(str(pthInside))}"
        pthFile.write_bytes(ask(strUrl))


def main() -> None:
    """Loads and saves every world, and keeps what the server wrote in the folder `saved`."""
    objBench = RealBench(Path(sys.argv[1]))
    objEngine = objBench.objEngine
    try:
        objBench.install(objBench.pthFolder / "server")
        objLayout = objEngine.objLayout
        assert objLayout is not None
        for strProject, strState, strFolder in WORLDS:
            strName = PurePosixPath(strFolder).name
            pthCame = objBench.pthFolder / "came" / strName
            fetch(strProject, strState, strFolder, pthCame)
            objEngine.import_world(pthCame)
            objBench.until(f"{strName} to be added", lambda: not objEngine.busy, 5)
            pthWorld = objLayout.worlds / saves.active_world(objLayout)
            intBefore = len(open_file(pthWorld / "Level.sav").bytData)
            objBench.start(f"the server with {strName}")
            time.sleep(60)
            print(strName, objEngine.objSnapshot.objInfo, objEngine.objSnapshot.objMetrics)
            objEngine.client().save()
            time.sleep(15)
            objBench.stop()
            print(f"{strName}: {intBefore:,} bytes before, {len(open_file(pthWorld / 'Level.sav').bytData):,} after")
            shutil.copytree(
                pthWorld, objBench.pthFolder / "saved" / strName, ignore=shutil.ignore_patterns("backup"), dirs_exist_ok=True
            )
    finally:
        objBench.close()


main()
