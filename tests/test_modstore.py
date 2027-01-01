"""Mods: what is in a package, where it goes, and that every one can be updated, turned off and taken out again."""

from __future__ import annotations

import io
import json
import shutil
import time
import urllib.error
from email.message import Message
from pathlib import Path

import pytest

from conftest import Bench, until
from shelf import Shelf, loaders, zipped
from xkpal.core import addons, mods
from xkpal.core import download as fetching
from xkpal.core.engine import modjobs
from xkpal.core.layout import ServerLayout
from xkpal.core.modstore import archive, byhand, keeper, nexus, packing, placing, thunder
from xkpal.core.modstore.goods import Found, Have, ModFile, Wish, plain_text
from xkpal.core.modstore.judge import Fit, judge
from xkpal.core.modstore.keeper import Keeper, Kept, Lacking, Origin
from xkpal.core.modstore.placing import Home
from xkpal.core.modstore.shown import gather


@pytest.fixture
def layout(tmp_path: Path) -> ServerLayout:
    """An empty Windows server, which is the kind that takes every sort of mod."""
    pthRoot = tmp_path / "server"
    pthRoot.mkdir()
    (pthRoot / "PalServer.exe").touch()
    return ServerLayout(pthRoot, True)


@pytest.fixture
def keep(tmp_path: Path) -> Keeper:
    """An empty list of mods."""
    return Keeper(tmp_path / "mods.json")


def everything(objLayout: ServerLayout) -> set[str]:
    """The names of all files on the server."""
    return {
        pthFile.relative_to(objLayout.pthRoot).as_posix() for pthFile in objLayout.pthRoot.rglob("*") if pthFile.is_file()
    }


def only(objLayout: ServerLayout, strName: str) -> mods.Mod:
    """The mod with this name, of which there has to be exactly one."""
    (objMod,) = (objMod for objMod in mods.list_mods(objLayout) if objMod.strName == strName)
    return objMod


@pytest.mark.parametrize(
    ("dicFiles", "strKinds", "tupPlaces"),
    [
        ({"Cool/Cool_P.pak": "", "Cool/Cool_P.ucas": "", "readme.txt": ""}, "Content mod", ("Cool_P.pak", "Cool_P.ucas")),
        ({"LogicMods/Thing.pak": "", "LogicMods/Thing.json": ""}, "Logic mod", ("Thing.json", "Thing.pak")),
        ({"Speed/Scripts/main.lua": ""}, "UE4SS mod", ("Speed/Scripts/main.lua",)),
        ({"Pal/Binaries/Win64/ue4ss/Mods/Speed/Scripts/main.lua": ""}, "UE4SS mod", ("Speed/Scripts/main.lua",)),
        (
            {"Scripts/main.lua": "", "Extra_P.pak": ""},
            "UE4SS mod and Content mod",
            ("Extra_P.pak", "My mod/Scripts/main.lua"),
        ),
        ({"More/items/a.json": "", "More/raw/b.jsonc": ""}, "PalSchema mod", ("More/items/a.json", "More/raw/b.jsonc")),
        ({"Any/PalSchema/mods/New/pals/a.json": ""}, "PalSchema mod", ("New/pals/a.json",)),
        ({"Info.json": "{}", "Paks/Big.pak": ""}, "Workshop mod", ("My mod/Info.json", "My mod/Paks/Big.pak")),
    ],
)
def test_each_kind_is_told_by_its_names(dicFiles: dict[str, str], strKinds: str, tupPlaces: tuple[str, ...]) -> None:
    """A list of names is enough to know what a package is, before it is even downloaded."""
    objPlan = placing.sort_out(list(dicFiles), "My mod")
    assert objPlan.kinds == strKinds
    assert tuple(sorted(strPlace for _, strPlace in objPlan.dicMoves.values())) == tupPlaces


def test_what_is_no_mod_is_said_in_words() -> None:
    """Saved games, programs and settings are turned down with a reason."""
    assert "saved game" in placing.refuse(["World/Level.sav"])
    assert "program" in placing.refuse(["Tool.exe"])
    assert "settings" in placing.refuse(["PalWorldSettings.ini"])
    assert placing.loader_of("UE4SS Experimental (Palworld)") == placing.UE4SS
    assert placing.loader_of("PalSchema") == placing.SCHEMA
    assert not placing.loader_of("Another mod")


def test_all_kinds_go_in_switch_and_come_out(layout: ServerLayout, keep: Keeper, tmp_path: Path) -> None:
    """Nothing of a mod is left behind, whatever kind it is."""
    pthScripts = loaders(layout)
    layout.paks.mkdir(parents=True, exist_ok=True)
    (layout.paks / "Pal-Windows.pak").write_text("game")
    setBefore = everything(layout)
    dicPackages = {
        "Cool_P": {"Cool/Cool_P.pak": "x", "Cool/Cool_P.ucas": "x"},
        "Thing": {"LogicMods/Thing.pak": "x", "LogicMods/Thing.modconfig.json": "{}"},
        "Speed": {"Speed/Scripts/main.lua": "print()", "Mods/shared/Types.lua": "x"},
        "More": {"More/items/a.json": "{}"},
        "Big mod": {"Info.json": json.dumps({"PackageName": "BigMod", "ModName": "Big mod"}), "Paks/Big.pak": "x"},
    }
    for strName, dicFiles in dicPackages.items():
        keep.put(layout, zipped(tmp_path / f"{strName}.zip", dicFiles), Origin(strName))
    assert {objKept.strName for objKept in keep.kept(layout)} == set(dicPackages)
    for strName in dicPackages:
        assert only(layout, strName).blnEnabled, strName
        mods.switch(layout, only(layout, strName), False)
        assert not only(layout, strName).blnEnabled, strName
        assert keep.holder(layout, only(layout, strName).pthLocation).strName == strName
        mods.switch(layout, only(layout, strName), True)
        assert only(layout, strName).blnEnabled, strName
        mods.switch(layout, only(layout, strName), False)
    (pthScripts / "Speed" / "Speed.log").write_text("It wrote this by itself.")
    for objKept in keep.kept(layout):
        keep.take_out(layout, objKept)
    assert everything(layout) - {"Mods/PalModSettings.ini"} == setBefore
    assert not (pthScripts / "Speed").exists()
    assert "BigMod" not in (layout.mods / "PalModSettings.ini").read_text()


def test_a_packed_mod_is_the_same_elsewhere(layout: ServerLayout, keep: Keeper, tmp_path: Path) -> None:
    """Each kind is packed from one server and taken in by another, also one that is turned off there."""
    loaders(layout)
    dicAll = {
        "Speed": {"Speed/Scripts/main.lua": "fast", "shared/words.lua": "words", "Speed/config.json": "{}"},
        "Eggs": {"PalSchema/mods/Eggs/raw/eggs.json": "{}"},
        "Thing": {"LogicMods/Thing.pak": "1", "LogicMods/Thing.json": "{}"},
        "Cool": {"Cool_P.pak": "1", "Cool_P.ucas": "2"},
        "Shop": {"Shop/Info.json": '{"PackageName": "Shop"}', "Shop/Paks/Shop_P.pak": "3"},
    }
    for strName, dicFiles in dicAll.items():
        keep.put(layout, zipped(tmp_path / f"{strName}.zip", dicFiles), Origin(strName))
    setBefore = everything(layout)
    for objShown in gather(layout, mods.list_mods(layout), keep):
        if packing.can_go(objShown) and objShown.strName == "Cool":
            mods.switch(layout, objShown.tupMods[0], False)
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "PalServer.exe").touch()
    objOther = ServerLayout(tmp_path / "other", True)
    loaders(objOther)
    objThere = Keeper(tmp_path / "there.json")
    lstAll = [objShown for objShown in gather(layout, mods.list_mods(layout), keep) if packing.can_go(objShown)]
    assert {objShown.strName for objShown in lstAll} == set(dicAll)
    for intNumber, objShown in enumerate(lstAll):
        pthPackage = packing.pack(layout, objShown, tmp_path / "way" / f"{intNumber}.zip")
        objThere.put(objOther, pthPackage, Origin(objShown.strName))
    assert everything(objOther) == setBefore
    lstThere = [objShown for objShown in gather(objOther, mods.list_mods(objOther), objThere) if packing.can_go(objShown)]
    assert sorted(map(packing.parts, lstThere)) == sorted(map(packing.parts, lstAll))
    assert [packing.size(objOther, objShown) for objShown in lstThere] == [packing.size(layout, objOne) for objOne in lstAll]


def test_a_missing_loader_is_named(layout: ServerLayout, keep: Keeper, tmp_path: Path) -> None:
    """The page can only offer to install what is missing when it knows what that is."""
    pthFile = zipped(tmp_path / "a.zip", {"More/items/a.json": "{}"})
    with pytest.raises(Lacking, match="UE4SS and PalSchema") as excLacking:
        keep.put(layout, pthFile, Origin("More"))
    assert excLacking.value.tupNeeds == (placing.UE4SS, placing.SCHEMA)
    assert not everything(layout) - {"PalServer.exe"}
    pthWhole = zipped(tmp_path / "b.zip", {"ue4ss/UE4SS.dll": "", "ue4ss/Mods/Speed/Scripts/main.lua": ""})
    with pytest.raises(ValueError, match="brings UE4SS along"):
        keep.put(layout, pthWhole, Origin("Speed"))


def update(objKeep: Keeper, objLayout: ServerLayout, pthFolder: Path, strVersion: str, dicFiles: dict[str, str]) -> Kept:
    """Puts one version of the same mod from Nexus Mods in the server."""
    objFrom = Origin("Speed", "nexus", "77", strVersion, strVersion)
    return objKeep.put(objLayout, zipped(pthFolder / f"{strVersion}.zip", dicFiles), objFrom)


def test_an_update_keeps_what_the_owner_changed(layout: ServerLayout, keep: Keeper, tmp_path: Path) -> None:
    """A new version replaces the old one, keeps changed settings, and can be taken back."""
    pthMod = loaders(layout) / "Speed"
    dicOld = {
        "Speed/Scripts/main.lua": "one",
        "Speed/Scripts/config.lua": "speed = 1",
        "Speed/readme.txt": "one",
        "Speed/old.lua": "",
    }
    dicNew = {
        "Speed/Scripts/main.lua": "two",
        "Speed/Scripts/config.lua": "speed = 2",
        "Speed/readme.txt": "two",
        "Speed/new.lua": "",
    }
    objFirst = update(keep, layout, tmp_path, "1.0", dicOld)
    assert not objFirst.dicBefore
    (pthMod / "Scripts" / "config.lua").write_text("speed = 9")
    with pytest.raises(ValueError, match="Stop the server"):
        keep.put(layout, zipped(tmp_path / "x.zip", dicNew), Origin("Speed", "nexus", "77", "2", "2"), blnRunning=True)
    mods.switch(layout, only(layout, "Speed"), False)

    objSecond = update(keep, layout, tmp_path, "2.0", dicNew)
    assert objSecond.strId == objFirst.strId
    assert [Path(strFile).name for strFile in objSecond.lstSpared] == ["config.lua"]
    assert (pthMod / "Scripts" / "main.lua").read_text() == "two"
    assert (pthMod / "Scripts" / "config.lua").read_text() == "speed = 9"
    assert (pthMod / "readme.txt").read_text() == "two"
    assert (pthMod / "new.lua").exists()
    assert not (pthMod / "old.lua").exists()
    assert not only(layout, "Speed").blnEnabled
    (objListed,) = keep.kept(layout)
    assert objListed.strVersion == "2.0"

    objBack = keep.go_back(layout, objListed)
    assert objBack.strVersion == "1.0"
    assert (pthMod / "Scripts" / "main.lua").read_text() == "one"
    assert (pthMod / "Scripts" / "config.lua").read_text() == "speed = 9"
    assert (pthMod / "old.lua").exists()
    assert not (pthMod / "new.lua").exists()
    with pytest.raises(ValueError, match="no older version"):
        keep.go_back(layout, objBack)


def test_other_peoples_files_are_never_written_over(layout: ServerLayout, keep: Keeper, tmp_path: Path) -> None:
    """Two mods with the same file, and files that were there before, are both left alone."""
    pthMine = zipped(tmp_path / "a.zip", {"Cool_P.pak": "mine"})
    keep.put(layout, pthMine, Origin("Mine", "nexus", "1"))
    with pytest.raises(ValueError, match="already installed"):
        keep.put(layout, pthMine, Origin("Mine", "nexus", "1"))
    with pytest.raises(ValueError, match="Mine already has"):
        keep.put(layout, zipped(tmp_path / "b.zip", {"Cool_P.pak": "other"}), Origin("Other", "nexus", "2"))
    (layout.paks / "~mods" / "Hand_P.pak").write_text("by hand")
    with pytest.raises(ValueError, match="Remove the old copy"):
        keep.put(layout, zipped(tmp_path / "c.zip", {"Hand_P.pak": "new"}), Origin("Hand", "nexus", "3"))
    # When it is the very same file, the mod is simply added to the list.
    keep.put(layout, zipped(tmp_path / "d.zip", {"Hand_P.pak": "by hand"}), Origin("Hand", "nexus", "3"))
    assert {objKept.strName for objKept in keep.kept(layout)} == {"Mine", "Hand"}
    with pytest.raises(ValueError, match="variants"):
        keep.put(layout, zipped(tmp_path / "e.zip", {"Fast/X_P.pak": "1", "Slow/X_P.pak": "2"}), Origin("X"))


def test_a_failed_update_leaves_the_old_version(
    layout: ServerLayout, keep: Keeper, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the disk is full or a file is in use halfway, the version from before is whole again."""
    pthMod = loaders(layout) / "Speed"
    update(keep, layout, tmp_path, "1.0", {"Speed/Scripts/main.lua": "one", "Speed/Scripts/a.lua": "one"})
    setBefore = everything(layout)
    fncPlace = keeper._place

    def fail(pthSource: Path, pthTarget: Path) -> None:
        """Works until the last file of the new version."""
        if pthSource.name == "z.lua":
            raise OSError("The disk is full.")
        fncPlace(pthSource, pthTarget)

    monkeypatch.setattr(keeper, "_place", fail)
    dicNew = {"Speed/Scripts/main.lua": "two", "Speed/Scripts/b.lua": "two", "Speed/Scripts/z.lua": "two"}
    with pytest.raises(OSError, match="full"):
        update(keep, layout, tmp_path, "2.0", dicNew)
    assert everything(layout) == setBefore
    assert (pthMod / "Scripts" / "main.lua").read_text() == "one"
    assert keep.kept(layout)[0].strVersion == "1.0"


def test_a_content_mod_that_is_off_stays_off_after_an_update(layout: ServerLayout, keep: Keeper, tmp_path: Path) -> None:
    """An update must not turn a mod on again behind somebody's back."""
    keep.put(layout, zipped(tmp_path / "a.zip", {"Cool_P.pak": "1"}), Origin("Cool", "nexus", "1"))
    mods.switch(layout, only(layout, "Cool_P"), False)
    keep.put(layout, zipped(tmp_path / "b.zip", {"Cool_P.pak": "2", "Cool_P.ucas": "2"}), Origin("Cool", "nexus", "1"))
    assert not only(layout, "Cool_P").blnEnabled
    assert not (layout.paks / "~mods" / "Cool_P.ucas").exists()
    mods.switch(layout, only(layout, "Cool_P"), True)
    assert (layout.paks / "~mods" / "Cool_P.pak").read_text() == "2"
    assert (layout.paks / "~mods" / "Cool_P.ucas").exists()
    keep.take_out(layout, keep.kept(layout)[0])
    assert not mods.list_mods(layout)


def test_the_list_of_ue4ss_is_followed(layout: ServerLayout) -> None:
    """A script mod that is on in mods.txt is turned off there, and the rest of that file stays as it is."""
    pthScripts = loaders(layout)
    (pthScripts / "Speed" / "Scripts").mkdir(parents=True)
    (pthScripts / "mods.txt").write_text("; Mine\nSpeed : 1\nSpeedTwo : 1\n")
    assert only(layout, "Speed").strKind == Home.SCRIPT
    mods.switch(layout, only(layout, "Speed"), False)
    assert (pthScripts / "mods.txt").read_text() == "; Mine\nSpeed : 0\nSpeedTwo : 1\n"
    assert only(layout, "PalSchema").strKind == "Mod loader"
    with pytest.raises(ValueError, match="cannot be turned off"):
        mods.switch(layout, only(layout, "PalSchema"), False)


@pytest.mark.skipif(archive._tool(".7z") is None, reason="No program for .7z files here")
def test_seven_zip_files_are_opened(tmp_path: Path) -> None:
    """Many mods come as .7z, which is opened with a program of the system."""
    pthFrom = tmp_path / "from"
    pthFrom.mkdir()
    (pthFrom / "Cool_P.pak").write_text("x")
    lstTool = archive._tool(".7z")
    if lstTool[1] == "-x":
        lstMake = [lstTool[0], "-c", "--format", "7zip", "-f", str(tmp_path / "a.7z"), "-C", str(pthFrom), "Cool_P.pak"]
    else:
        lstMake = [lstTool[0], "a", str(tmp_path / "a.7z"), str(pthFrom / "Cool_P.pak")]
    archive._run(lstMake, pthFrom)
    assert archive.unpack(tmp_path / "a.7z", tmp_path / "to") == ["Cool_P.pak"]
    (tmp_path / "bad.7z").write_text("This is no archive.")
    with pytest.raises(ValueError, match="could not be opened"):
        archive.unpack(tmp_path / "bad.7z", tmp_path / "bad")
    shutil.copy(pthFrom / "Cool_P.pak", tmp_path / "One_P.pak")
    assert archive.unpack(tmp_path / "One_P.pak", tmp_path / "one") == ["One_P.pak"]


# Websites


def test_pages_become_plain_words() -> None:
    """The text of a mod page keeps its words and lists, and loses everything else."""
    strPage = "[size=4]Fast[/size]<br />[img]https://x.invalid/a.png[/img][list][*]One[*]<b>Two</b> &amp; more[/list]"
    assert plain_text(strPage) == "Fast\n\n- One\n- Two & more"


@pytest.mark.parametrize(
    ("strText", "enmFit"),
    [
        ("Works on dedicated servers. Put it in PalServer/Pal/Content/Paks.", Fit.SERVER),
        ("This is a client side only mod, it also works on dedicated servers you play on.", Fit.PLAYER),
        ("Do not install this on your dedicated server.", Fit.PLAYER),
        ("Makes the grass green.", Fit.UNKNOWN),
    ],
)
def test_a_page_says_who_a_mod_is_for(strText: str, enmFit: Fit) -> None:
    """People see at a glance if a mod belongs on the server at all."""
    assert judge(strText) is enmFit


def test_too_many_questions_are_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    """A website that wants a rest is no broken website, and people hear how long it takes."""
    dicAnswer = Message()
    dicAnswer["X-RateLimit-Remaining"], dicAnswer["X-RateLimit-Reset"] = "0", str(time.time() + 1500)

    def refuse(*_varAll: object, **_varMore: object) -> None:
        """What GitHub answers after sixty questions."""
        raise urllib.error.HTTPError("https://api.github.com/x", 403, "rate limit", dicAnswer, io.BytesIO())

    monkeypatch.setattr(fetching._objOpener, "open", refuse)
    with pytest.raises(fetching.DownloadError, match=r"too many questions from your network\. Try again in 2[45] min"):
        fetching.fetch_json("https://api.github.com/x")


def test_a_mod_from_a_website_is_added_updated_and_put_back(
    bench: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole way: look, see what is missing, get it, hear of a new version, get that, and go back."""
    objEngine, objShelf = bench.objEngine, Shelf()

    def give(_strUrl: str, pthTarget: Path, *_varAll: object, **_varMore: object) -> Path:
        """Hands over the file without a network."""
        return zipped(pthTarget, {"Speed/Scripts/main.lua": objShelf.strVersion})

    monkeypatch.setattr(modjobs, "download", give)
    bench.enable("mods", "mod_store")
    until(lambda: objEngine.objFeatures.get("mod_store"))
    objPart = objEngine.objFeatures.get("mod_store")
    objPart.tupSources = (objShelf,)
    with pytest.raises(fetching.DownloadError, match="turned off"):
        objPart.find(objShelf.strId, Wish())
    objEngine.settings.objModStore.blnThunder = True

    (objFound,) = objPart.find(objShelf.strId, Wish("speed"))[1]
    objDetails = objPart.details(objFound)
    assert [objAddon.strId for objAddon in objPart.missing(objDetails)] == ["ue4ss"]
    objTask = objPart.fetch(objFound, objDetails.lstFiles[0])
    assert objTask.objFinished.wait(20)
    assert "needs UE4SS" in objTask.strProblem

    def install(_objAddon: addons.Addon, *_varAll: object) -> str:
        """A loader that cannot be had."""
        raise fetching.DownloadError("GitHub is away.")

    # With its loader it is one job. When that one fails, nothing of it stays.
    with monkeypatch.context() as objPatch:
        objPatch.setattr(objEngine.objAddons, "install", install)
        objTask = objPart.fetch(objFound, objDetails.lstFiles[0], [addons.UE4SS])
        assert objTask.objFinished.wait(20) and objTask.strProblem == "GitHub is away."
        assert not objPart.installed(objFound)

    pthScripts = loaders(objEngine.objLayout)
    assert not objPart.missing(objDetails)
    objTask = objPart.fetch(objFound, objDetails.lstFiles[0])
    assert objTask.objFinished.wait(20) and not objTask.strProblem
    pthMain = pthScripts / "Speed" / "Scripts" / "main.lua"
    assert pthMain.read_text() == "1.0"
    objPart.check()
    assert not objPart.newer()

    objShelf.strVersion = "2.0"
    objPart.check()
    objPart.check()
    ((objKept, objFile),) = objPart.newer()
    assert bench.titles().count("Speed 2.0 is out") == 1
    bench.up()
    objTask = objPart.update(objKept, objFile)
    assert objTask.objFinished.wait(60) and not objTask.strProblem
    bench.ready()
    assert pthMain.read_text() == "2.0"
    assert not objPart.newer()
    assert "Updated Speed 2.0" in bench.titles()

    objTask = objEngine.undo_mod(objPart.kept()[0])
    assert objTask.objFinished.wait(60) and not objTask.strProblem
    bench.ready()
    assert pthMain.read_text() == "1.0"
    with pytest.raises(ValueError, match="Stop the server"):
        objEngine.remove_mod(only(objEngine.objLayout, "Speed"))
    objEngine.stop_server()
    until(lambda: not objEngine.busy and not objEngine.objSnapshot.running)
    assert objEngine.remove_mod(only(objEngine.objLayout, "Speed")) == "Speed"
    assert not pthMain.parent.parent.exists()


def test_a_download_by_the_browser_is_recognized(bench: Bench, tmp_path: Path) -> None:
    """The file goes in when it is complete, and other files in the folder are left alone."""
    objEngine = bench.objEngine
    pthFolder = tmp_path / "Downloads"
    pthFolder.mkdir()
    zipped(pthFolder / "Old-77-1-0.zip", {"Old_P.pak": "x"})
    bench.enable("mods", "mod_store")
    until(lambda: objEngine.objFeatures.get("mod_store"))
    objPart = objEngine.objFeatures.get("mod_store")
    objFound = Found("nexus", "77", "Cool")
    objPart.await_file(objFound, ModFile("5", "Cool file", "1.2", intSize=0), pthFolder)
    objPart.objAwaited.dblSince = time.time() + 6  # As if the old file had been there for longer.
    pthPart = pthFolder / "Cool-77-1-2-1700000000.zip.crdownload"
    zipped(pthPart, {"Cool_P.pak": "x"})
    zipped(pthFolder / "Something else.zip", {"Other_P.pak": "x"})
    time.sleep(1)
    assert "Cool file" in objPart.strArrival or "browser" in objPart.strArrival
    objPart.objAwaited.dblSince = time.time() - 1
    (pthFolder / "Old-77-1-0.zip").unlink()
    pthDone = pthPart.rename(pthPart.with_suffix(""))
    until(lambda: objEngine.objMods.kept(objEngine.objLayout))
    (objKept,) = objEngine.objMods.kept(objEngine.objLayout)
    assert (objKept.strName, objKept.strMod, objKept.strVersion) == ("Cool", "77", "1.2")
    assert [objMod.strName for objMod in mods.list_mods(objEngine.objLayout)] == ["Cool_P"]
    assert pthDone.exists()
    assert objPart.objAwaited is None


def test_several_loaders_are_one_job(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """They go in one after the other, in the order that was asked for."""
    objEngine = bench.objEngine
    lstDone: list[str] = []

    def install(objAddon: addons.Addon, *_varAll: object) -> str:
        """Writes down the order."""
        lstDone.append(objAddon.strId)
        return "1.0"

    monkeypatch.setattr(objEngine.objAddons, "install", install)
    monkeypatch.setattr(objEngine.objAddons, "version", lambda *_varAll: "1.0")
    objTask = objEngine.install_addon(addons.UE4SS, addons.PALSCHEMA)
    assert objTask.objFinished.wait(20) and not objTask.strProblem
    assert lstDone == ["ue4ss", "palschema"]


def test_one_line_for_each_package(bench: Bench, tmp_path: Path) -> None:
    """A package with two mods is one line, a mod that was there before stands alone, and loaders belong to nobody."""
    objEngine, objLayout = bench.objEngine, bench.objEngine.objLayout
    pthScripts = loaders(objLayout)
    (pthScripts / "Older" / "Scripts").mkdir(parents=True)
    (pthScripts / "Older" / "Scripts" / "main.lua").touch()
    objEngine.add_mod(zipped(tmp_path / "Both.zip", {"One/Scripts/main.lua": "x", "Two_P.pak": "x"}))
    dicShown = {objShown.strName: objShown for objShown in objEngine.shown_mods()}
    assert set(dicShown) == {"UE4SS", "PalSchema", "Older", "Both"}
    assert len(dicShown["Both"].tupMods) == 2
    assert (dicShown["Both"].strFrom, dicShown["Older"].strFrom, dicShown["UE4SS"].strFrom) == ("A file", "", "")
    assert not dicShown["UE4SS"].can_switch
    objEngine.switch_mod(dicShown["Both"], False)
    dicShown = {objShown.strName: objShown for objShown in objEngine.shown_mods()}
    assert not dicShown["Both"].on
    assert sorted(dicShown["Both"].strKind.split(" and ")) == ["Content mod", "UE4SS mod"]


def test_a_newer_file_on_nexus(monkeypatch: pytest.MonkeyPatch) -> None:
    """Authors work in different ways: some move old files away, some leave them, and some have variants."""

    def row(intFile: int, strName: str, strVersion: str, strGroup: str) -> dict[str, object]:
        """A file as the website describes it. A higher number is a later one."""
        return {"fileId": intFile, "name": strName, "version": strVersion, "category": strGroup, "date": intFile}

    dicAnswer = {
        "m1": [row(1, "PalEdit v0.1", "0.1", "MAIN"), row(2, "PalEdit V0.13.2", "0.13.2", "MAIN")],
        "m2": [row(3, "Menu", "1.8", "ARCHIVED"), row(4, "Menu", "1.9", "MAIN"), row(5, "Menu", "1.9io", "MAIN")],
        "m3": [row(6, "Old name", "1", "OLD_VERSION"), row(7, "New name", "2", "MAIN")],
        "m4": [row(8, "Old", "1", "OLD_VERSION"), row(9, "Big", "2", "MAIN"), row(10, "Small", "2", "MAIN")],
        "m5": [row(11, "Bases", "1", "MAIN"), row(12, "Bases, larger", "2", "OPTIONAL")],
    }
    objNexus = nexus.Nexus()
    monkeypatch.setattr(objNexus, "_ask", lambda _strQuestion: dicAnswer)
    lstHave = [Have(strId, strId[0], strId[1:]) for strId in ("11", "12", "23", "24", "36", "48", "511", "599")]
    dicNewer = {strId: objFile.strId for strId, objFile in objNexus.newer(lstHave).items()}
    assert dicNewer == {"11": "2", "23": "5", "36": "7", "48": ""}


@pytest.mark.parametrize(
    ("tupInside", "lstSaid"),
    [
        (("A_P.pak", "readme.txt"), [("Put every file named A_P in this folder:", "Pal/Content/Paks/~mods")]),
        (
            ("Speed/Scripts/main.lua",),
            [
                ("Put the folder Speed in this folder:", "Pal/Binaries/Win64/ue4ss/Mods"),
                ("Put an empty file in it that turns the mod on:", "Speed/enabled.txt"),
            ],
        ),
        (
            ("mod/dlls/main.dll",),
            [
                ("Rename the folder mod to Speed, and put it in this folder:", "Pal/Binaries/Win64/ue4ss/Mods"),
                ("Put an empty file in it that turns the mod on:", "Speed/enabled.txt"),
            ],
        ),
        (
            ("Scripts/main.lua",),
            [
                ("Make a folder named Speed in this folder, and put everything in it:", "Pal/Binaries/Win64/ue4ss/Mods"),
                ("Put an empty file in it that turns the mod on:", "Speed/enabled.txt"),
            ],
        ),
        ((), [("Files that end with .pak go in this folder:", "Pal/Content/Paks/~mods")]),
    ],
)
def test_the_steps_by_hand_lead_to_the_places_this_app_uses(
    tmp_path: Path, tupInside: tuple[str, ...], lstSaid: list[tuple[str, str]]
) -> None:
    """Also before the loader is there. A mod for players is about their game."""
    objLayout, objFile = ServerLayout(tmp_path, blnWindows=True), ModFile("1", "Speed", tupInside=tupInside)
    lstSteps = byhand.steps(objLayout, objFile, "Speed", "Nexus Mods", "https://example.com", [addons.UE4SS])
    assert [objStep.strWords for objStep in lstSteps][:2] == [
        "Stop the server.",
        "Download UE4SS and unpack it in this folder:",
    ]
    assert lstSteps[2].strPage == "https://example.com"
    assert [(objStep.strWords, objStep.strPath) for objStep in lstSteps[3 : 3 + len(lstSaid)]] == lstSaid
    lstOwn = byhand.steps(byhand.players_own(), objFile, "Speed", "Nexus Mods", "", [], blnPlayer=True)
    assert (lstOwn[-1].strWords, lstOwn[2].strPath) == ("Start the game.", lstSaid[0][1])


def test_the_end_of_a_file_says_what_is_in_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing else of it is fetched, and a page is fine without it."""
    bytAll = zipped(tmp_path / "a.zip", {"big.bin": "x" * 400_000, "A_P.pak": "x"}).read_bytes()
    lstAnswers = [b"no zip", bytAll[-300:]]
    monkeypatch.setattr(thunder, "fetch_bytes", lambda _strAddress, **_varMore: lstAnswers.pop(0))
    objFile, objSource = ModFile("1", "A", strAddress="https://thunderstore.io/a"), thunder.Thunder()
    assert [objSource._inside(objFile) for _ in range(3)] == [(), ("big.bin", "A_P.pak"), ("big.bin", "A_P.pak")]
