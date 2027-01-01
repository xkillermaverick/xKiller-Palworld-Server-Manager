"""Lets the newest real server load worlds of an older Palworld and save them, to see today's format with people in it.

After that the save editor changes every world, the server loads and saves it once more, and all changes have to be there.
Then every player comes back out of the world as it was at first, written by an older Palworld, and the server loads that too.

Run it with: python tools/real_world.py <folder to work in>. It downloads about 5 GB, so it is run at GitHub. The worlds
are test worlds other projects published. They are fetched when needed and are not part of this app.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import urllib.request
from dataclasses import fields, replace
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

from realbench import RealBench

from xkpal.core import saves, versions
from xkpal.core.layout import ServerLayout
from xkpal.core.tasks import Task
from xkpal.core.worlds import recall
from xkpal.core.worlds.edit import WorldEdit
from xkpal.core.worlds.savefile import SaveError, open_file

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
    """Reads a page or a file. GitHub answers more often when it knows who asks."""
    dicHeaders = {"User-Agent": "xkpal"}
    if strUrl.startswith("https://api.github.com/") and (strToken := os.environ.get("GITHUB_TOKEN")):
        dicHeaders["Authorization"] = f"Bearer {strToken}"
    with urllib.request.urlopen(urllib.request.Request(strUrl, headers=dicHeaders), timeout=60) as varAnswer:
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


def change(pthWorld: Path) -> WorldEdit:
    """Makes one change of every kind. Whatever a world has no room for is left out."""
    objEdit = WorldEdit(pthWorld)
    objFirst = objEdit.objNow
    lstPals = [objOne for objOne in objFirst.dicBeings.values() if not objOne.blnPerson]
    objFolk = next(objOne for objOne in objFirst.dicFolks.values() if objOne.strPalbox in objFirst.dicBoxes)
    strBag = objFolk.dicBags["bag"]
    dicBest = {"level": 80, "stars": 4, "talents": {"health": 100, "attack": 99, "defense": 98}, "souls": {"work": 3}}
    dicBest |= {"name": "Größe 日本", "passives": ["Legend", "Rare"], "moves": ["AcidRain"], "trust": 200_000, "heal": True}
    lstWanted = [
        {"do": "pal", "id": lstPals[0].strId, "set": dicBest},
        {"do": "pal", "id": lstPals[0].strId, "set": {"lucky": True, "gender": "Male", "work": {"Handcraft": 5}}},
        {"do": "clone", "id": lstPals[0].strId, "times": 3, "to": objFolk.strPalbox},
        {"do": "add", "to": objFolk.strPalbox, "set": {"kind": "PinkCat", "level": 20, "passives": ["Legend"]}},
        *({"do": "remove", "id": objPal.strId} for objPal in lstPals[3:5]),
        *({"do": "move", "id": objPal.strId, "to": objFolk.strPalbox} for objPal in lstPals[1:2]),
        *({"do": "add", "to": objBase.strBox, "set": {"kind": "Anubis", "level": 30}} for objBase in objEdit.lstBases[:2]),
        {"do": "player", "id": objFolk.strId, "set": {"name": "New name", "level": 33, "points": 12, "heal": True}},
        {"do": "player", "id": objFolk.strId, "set": {"technology": 500, "ancient": 70, "stats": {"health": 7}}},
        {"do": "item", "in": strBag, "item": "Wood", "count": 500},
        {"do": "item", "in": strBag, "item": "Shield_03"},
        {"do": "item", "in": strBag, "item": "AssaultRifle_Default5"},
        {"do": "item", "in": strBag, "place": min(objFirst.dicStores[strBag].dicStacks), "count": 0},
        {"do": "repair", "in": objFolk.dicBags["armor"]},
    ]
    for dicOne in lstWanted:
        try:
            objEdit.apply(dicOne)
        except SaveError as excWhy:
            print(f"  left out: {dicOne['do']}: {excWhy}")
    objEdit.write(pthWorld)
    return objEdit


def bring_back(pthWorld: Path, pthThen: Path) -> WorldEdit:
    """Brings every player back as the world had them at first."""
    objEdit, objThen = WorldEdit(pthWorld), WorldEdit(pthThen)
    for strPlayer in objThen.objNow.dicFolks.keys() & objEdit.objNow.dicFolks.keys():
        try:
            dicDone = objEdit.apply(recall.wanted(objThen, strPlayer, set(recall.PARTS)))
            print(f"  {strPlayer}: {len(dicDone['pals'])} Pals then, without room: {dicDone['left']}")
        except SaveError as excWhy:
            print(f"  left out: {strPlayer}: {excWhy}")
    objEdit.write(pthWorld)
    return objEdit


def compare(objWanted: WorldEdit, pthWorld: Path) -> list[str]:
    """What the server did not keep. It may heal, feed and pay out, so only what somebody chose is looked at."""
    objSeen, lstLost = WorldEdit(pthWorld).objNow, []
    setNow = {"exp", "food", "sanity", "health", "ill", "trust", "trust_rank", "known"}
    for strId, objWish in objWanted.objNow.dicBeings.items():
        objOne = objSeen.dicBeings.get(strId)
        if objOne is None:
            lstLost.append(f"{objWish.dicShown} is gone")
            continue
        for strName, varWish in objWish.dicShown.items():
            # A Pal without an attack gets the ones it knows from the game.
            blnFilled = strName == "moves" and not varWish
            if strName not in setNow and not blnFilled and objOne.dicShown[strName] != varWish:
                lstLost.append(f"{strId} {strName}: {varWish} became {objOne.dicShown[strName]}")
        if (objOne.strBox, objOne.intPlace, objOne.strGroup) != (objWish.strBox, objWish.intPlace, objWish.strGroup):
            lstLost.append(f"{strId} is at another place")
    lstLost += [f"{strId} came back" for strId in objSeen.dicBeings if strId not in objWanted.objNow.dicBeings]
    for strId, objStore in objWanted.objNow.dicStores.items():
        dicSeen = objSeen.dicStores[strId].dicStacks if strId in objSeen.dicStores else {}
        if strId in {strBag for objFolk in objSeen.dicFolks.values() for strBag in objFolk.dicBags.values()}:
            lstLost += [
                f"{strId} place {intPlace}: {objStack} became {dicSeen.get(intPlace)}"
                for intPlace, objStack in objStore.dicStacks.items()
                if dicSeen.get(intPlace) != objStack
            ]
    for strId, objWish in objWanted.objNow.dicFolks.items():
        objFolk = objSeen.dicFolks.get(strId)
        if objFolk is not None and sorted(objWish.lstTechnology) == sorted(objFolk.lstTechnology):
            # The game puts what a player has learned in an order of its own.
            objFolk = replace(objFolk, lstTechnology=objWish.lstTechnology)
        lstLost += [
            f"player {strId} {objOne.name}: {getattr(objWish, objOne.name)} became {getattr(objFolk, objOne.name, None)}"
            for objOne in fields(objWish)
            if objOne.compare and getattr(objWish, objOne.name) != getattr(objFolk, objOne.name, None)
        ]
    return lstLost


def from_the_next(objBench: RealBench, pthNext: Path) -> None:
    """Gives a second server the version of the first one. Steam has to find every file right, and send nothing."""
    objEngine, objTask = objBench.objEngine, Task("Copying")
    objFirst, objNext = objEngine.objLayout, ServerLayout(pthNext, objEngine.objLayout.blnWindows)
    versions._SPARE = 0  # The computers of GitHub have a small disk.
    dblBegan = time.monotonic()
    versions.bring(objFirst, objNext, objTask)
    dblCopied = time.monotonic() - dblBegan
    dicMissing = {
        pthFile.relative_to(objFirst.pthRoot).as_posix(): pthFile.stat().st_size
        for pthFile in objFirst.pthRoot.rglob("*")
        if pthFile.is_file() and not (pthNext / pthFile.relative_to(objFirst.pthRoot)).exists()
    }
    print(f"not copied: {len(dicMissing)} files, {sum(dicMissing.values()):,} bytes: {sorted(dicMissing.items())[:60]}")
    lstSent: list[str] = []
    fncUpdate = objTask.update

    def update(strWords: str = "", *varMore: Any, **dicMore: Any) -> None:
        """Remembers when Steam says that it downloads."""
        if "ownload" in strWords and "SteamCMD" not in strWords:
            lstSent.append(strWords)
        fncUpdate(strWords, *varMore, **dicMore)

    objTask.update = update
    objEngine.steamcmd.install(objNext, objTask, lambda strLine: print("  ", strLine))
    print(
        f"copied in {dblCopied:.0f} s, checked by Steam in {time.monotonic() - dblBegan - dblCopied:.0f} s, sent: {lstSent}"
    )
    assert versions.identify(objNext).strBuild == versions.identify(objFirst).strBuild
    assert not lstSent, "Steam still sent something"
    shutil.rmtree(pthNext)


def next_season(objBench: RealBench) -> None:
    """Ends the season while the server runs. Palworld has to make a new world under the new ID, and keep the old one."""
    objEngine = objBench.objEngine
    objLayout = objEngine.objLayout
    assert objLayout is not None
    strOld = saves.active_world(objLayout)
    objBench.start("the server before the season ends")
    objEngine.next_season()
    objBench.until("the new season", lambda: objEngine.objSeasons.lstPast and objBench.ready(), 10)
    time.sleep(30)
    objEngine.client().save()
    time.sleep(15)
    strNew = saves.active_world(objLayout)
    objBench.stop()
    print("The seasons so far:", objEngine.objSeasons.lstPast)
    assert strNew != strOld and (objLayout.worlds / strNew / "Level.sav").is_file(), "Palworld made no world of its own"
    assert (objLayout.worlds / strOld / "Level.sav").is_file() and objEngine.objSeasons.lstPast[0].lstPlayers
    print(f"New world {strNew}: {sorted(pthOne.name for pthOne in (objLayout.worlds / strNew).iterdir())}")


def main() -> None:
    """Loads and saves every world, and keeps what the server wrote in the folder `saved`."""
    objBench = RealBench(Path(sys.argv[1]))
    objEngine = objBench.objEngine
    try:
        objBench.install(objBench.pthFolder / "server")
        from_the_next(objBench, objBench.pthFolder / "next")
        objLayout = objEngine.objLayout
        assert objLayout is not None
        dicLost = {}
        for strProject, strState, strFolder in (*WORLDS, ("", "", "tests/worlds/small")):
            strName = PurePosixPath(strFolder).name
            pthCame = objBench.pthFolder / "came" / strName
            if strProject:
                fetch(strProject, strState, strFolder, pthCame)
            else:
                shutil.copytree(strFolder, pthCame, ignore=shutil.ignore_patterns("WorldOption.sav"))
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
            for strWhat, fncDo in (
                ("changed", change),
                ("brought back", lambda pthNow, pthCame=pthCame: bring_back(pthNow, pthCame)),
            ):
                objEdit = fncDo(pthWorld)
                objBench.start(f"the server with {strName}, {strWhat}")
                time.sleep(30)
                objEngine.client().save()
                time.sleep(15)
                objBench.stop()
                dicLost[f"{strName}, {strWhat}"] = lstLost = compare(objEdit, pthWorld)
                print(f"{strName}, {strWhat}: {len(objEdit.lstChanges)} changes, not kept: {lstLost or 'none'}")
        assert not any(dicLost.values()), dicLost
        next_season(objBench)
    finally:
        objBench.close()


main()
