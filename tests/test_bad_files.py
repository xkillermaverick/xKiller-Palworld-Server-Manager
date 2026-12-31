"""Damaged and dressed-up files at every place where somebody can bring one in.

Each of them is refused with a sentence for people. Nothing lands outside its folder, and the file itself stays as it was.
"""

from __future__ import annotations

import io
import json
import random
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from xkpal.core import backup, eventlook, lookfile, mending, presets, themefile
from xkpal.core.engine import PROBLEMS
from xkpal.core.modstore import archive
from xkpal.core.site.plugins import Plugins
from xkpal.core.tasks import Task
from xkpal.core.worlds import convert, palfile, sources
from xkpal.core.worlds.savefile import open_file


def _zip(dicFiles: dict[str, bytes], intHow: int = zipfile.ZIP_DEFLATED) -> bytes:
    """A packed file with these files in it."""
    filPacked = io.BytesIO()
    with zipfile.ZipFile(filPacked, "w", intHow) as filAll:
        for strName, bytData in dicFiles.items():
            filAll.writestr(strName, bytData)
    return filPacked.getvalue()


def _spoiled(bytAll: bytes, strName: str) -> bytes:
    """The same with nonsense in the middle of one packed file. Its table at the end is still whole."""
    with zipfile.ZipFile(io.BytesIO(bytAll)) as filAll:
        objOne = filAll.getinfo(strName)
        intFrom = objOne.header_offset + 30 + len(objOne.filename)
        intMany = objOne.compress_size
    bytNonsense = random.Random(3).randbytes(intMany)
    return bytAll[:intFrom] + bytNonsense + bytAll[intFrom + intMany :]


def _locked(bytAll: bytes) -> bytes:
    """The same with the mark for a password at every file."""
    bytNew = bytearray(bytAll)
    for bytMark, intFlags in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        intAt = bytNew.find(bytMark)
        while intAt >= 0:
            bytNew[intAt + intFlags] |= 1
            intAt = bytNew.find(bytMark, intAt + 4)
    return bytes(bytNew)


def _unknown_packing(bytAll: bytes) -> bytes:
    """The same, packed in a way that Python does not know."""
    bytNew = bytearray(bytAll)
    for bytMark, intPlace in ((b"PK\x03\x04", 8), (b"PK\x01\x02", 10)):
        intAt = bytNew.find(bytMark)
        while intAt >= 0:
            bytNew[intAt + intPlace] = 97
            intAt = bytNew.find(bytMark, intAt + 4)
    return bytes(bytNew)


_NOISE = random.Random(7).randbytes(200_000)
# What a good file of each place looks like from outside, so the damage is found inside it.
_WORLD = _zip({"Level.sav": _NOISE, "LevelMeta.sav": _NOISE[:900]})
_MOD = _zip({"Mod/Paks/Thing_P.pak": _NOISE})
_PLUGIN = _zip({"page/plugin.json": b'{"name": "Page"}', "page/index.html": b"<p>" * 9000})
_LOOK = _zip({lookfile.MAIN: b'{"name": "Look"}', f"{lookfile.MEDIA}.png": _NOISE})
_BACKUP = _zip({"world/Level.sav": _NOISE, backup.MANIFEST: b'{"world": "0123456789ABCDEF0123456789ABCDEF"}'})

_BAD: dict[str, Callable[[bytes, str], bytes]] = {
    "empty": lambda _bytGood, _strInside: b"",
    "cut off": lambda bytGood, _strInside: bytGood[: len(bytGood) // 2],
    "noise": lambda _bytGood, _strInside: _NOISE,
    "a picture": lambda _bytGood, _strInside: b"\x89PNG\r\n\x1a\n" + _NOISE[:5000],
    "spoiled inside": _spoiled,
    "with a password": lambda bytGood, _strInside: _locked(bytGood),
    "packed in another way": lambda bytGood, _strInside: _unknown_packing(bytGood),
    "deep": lambda _bytGood, _strInside: b"[" * 100_000,
    "text": lambda _bytGood, _strInside: json.dumps({"settings": 5, "designs": 7, "pals": "x", "name": 3}).encode(),
}


def _world(pthFile: Path, pthWork: Path) -> Any:
    """A world is copied out of a zip and its big file is opened."""
    objFound = sources.from_path(pthFile)
    sources.fetch(objFound, pthWork / "world")
    return open_file(pthWork / "world" / "Level.sav")


# Each place: how the file ends, a good one, a file inside it, and what the app does with it.
_PLACES: dict[str, tuple[str, bytes, str, Callable[[Path, Path], Any]]] = {
    "world": (".zip", _WORLD, "Level.sav", _world),
    "mod": (".zip", _MOD, "Mod/Paks/Thing_P.pak", lambda pthFile, pthWork: archive.unpack(pthFile, pthWork / "mod")),
    "plug-in": (".zip", _PLUGIN, "page/index.html", lambda pthFile, pthWork: Plugins(pthWork / "plugins").add(pthFile)),
    "look": (".zip", _LOOK, f"{lookfile.MEDIA}.png", lookfile.open_look),
    "backup": (".zip", _BACKUP, "world/Level.sav", lambda pthFile, _pthWork: backup.check(pthFile)),
    "name of a backup": (".zip", _BACKUP, backup.MANIFEST, lambda pthFile, _pthWork: backup.world_in(pthFile)),
    "save": (".sav", _WORLD, "Level.sav", lambda pthFile, pthWork: convert.convert_file(pthFile, pthWork / "a.json")),
    "save as text": (
        ".json",
        _WORLD,
        "Level.sav",
        lambda pthFile, pthWork: convert.convert_file(pthFile, pthWork / "a.sav"),
    ),
    "rules of a world": (".sav", _WORLD, "Level.sav", lambda pthFile, _pthWork: presets.bring(pthFile)),
    "preset": (".json", _WORLD, "Level.sav", lambda pthFile, _pthWork: presets.bring(pthFile)),
    "settings": (".ini", _WORLD, "Level.sav", lambda pthFile, _pthWork: presets.bring(pthFile)),
    "settings of AMP": (".kvp", _WORLD, "Level.sav", lambda pthFile, _pthWork: presets.bring(pthFile)),
    "Pals": (".json", _WORLD, "Level.sav", lambda pthFile, _pthWork: palfile.read(pthFile)),
    "log design": (".json", _WORLD, "Level.sav", lambda pthFile, pthWork: eventlook.bring(pthFile, pthWork / "own.json")),
    "theme": (".json", _WORLD, "Level.sav", lambda pthFile, pthWork: themefile.add(pthFile, pthWork)),
}


@pytest.mark.parametrize("strHow", _BAD)
@pytest.mark.parametrize("strPlace", _PLACES)
def test_a_bad_file_is_refused_in_words(strPlace: str, strHow: str, tmp_path: Path) -> None:
    """No place breaks on a bad file, and the original is not touched."""
    strEnding, bytGood, strInside, fncUse = _PLACES[strPlace]
    pthFile, pthWork = tmp_path / f"brought{strEnding}", tmp_path / "work"
    bytBad = _BAD[strHow](bytGood, strInside)
    pthFile.write_bytes(bytBad)
    pthWork.mkdir()
    with pytest.raises(PROBLEMS) as objSaid:
        fncUse(pthFile, pthWork)
    strWords = str(objSaid.value)
    assert strWords.endswith((".", ")")) and " " in strWords, strWords
    assert "Error -" not in strWords and "0x" not in strWords and "codec" not in strWords, strWords
    assert pthFile.read_bytes() == bytBad
    assert {pthOne.name for pthOne in tmp_path.iterdir()} == {pthFile.name, "work"}


_ID = "0123456789ABCDEF0123456789ABCDEF"
_WHOLE = _zip(
    {
        "world/Level.sav": _NOISE,
        "world/Players/A.sav": _NOISE[:9000],
        "world/Players/B.sav": _NOISE[9000:20000] + b"PK\x03\x04 is only a word here",
        "config/PalWorldSettings.ini": b"[/Script/Pal.PalGameWorldSettings]",
        backup.MANIFEST: json.dumps({"format": 1, "world": _ID, "made": "2026-12-30T04:05:06"}).encode(),
    }
)


def _inside(varBackup: Path | io.BytesIO) -> dict[str, bytes]:
    """Everything in a backup."""
    with zipfile.ZipFile(varBackup) as filAll:
        return {strName: filAll.read(strName) for strName in filAll.namelist()}


def test_the_rest_of_a_damaged_backup_is_saved(tmp_path: Path) -> None:
    """One player's file is gone and everything else is there. The damaged one stays, and the new one counts as its age."""
    pthOld = tmp_path / "palworld-20261230-040506-auto.zip"
    bytOld = _spoiled(_WHOLE, "world/Players/A.sav")
    pthOld.write_bytes(bytOld)
    objNew, lstLost, blnCut = mending.mend(pthOld, "", Task("Mend"))
    assert lstLost == ["Players/A.sav"] and not blnCut
    assert backup.check(objNew.pthLocation) == _ID
    dicWhole, dicNew = _inside(io.BytesIO(_WHOLE)), _inside(objNew.pthLocation)
    assert {strName: dicNew[strName] == dicWhole[strName] for strName in dicNew if strName != backup.MANIFEST} == {
        "world/Level.sav": True,
        "world/Players/B.sav": True,
        "config/PalWorldSettings.ini": True,
    }
    assert pthOld.read_bytes() == bytOld
    assert [objOne.strReason for objOne in backup.list_backups(tmp_path)] == [backup.MENDED, "auto"]
    assert mending.mend(pthOld, "", Task("Mend"))[0].pthLocation != objNew.pthLocation


def test_a_backup_that_was_cut_off_is_saved_as_far_as_it_goes(tmp_path: Path) -> None:
    """Its table is missing, so it cannot be opened at all. The world to put it in is the one in use."""
    pthOld = tmp_path / "palworld-20261230-040506-manual.zip"
    pthOld.write_bytes(_WHOLE[: _WHOLE.index(b"world/Players/B.sav") + 500])
    with pytest.raises(backup.BackupError):
        backup.check(pthOld)
    objNew, lstLost, blnCut = mending.mend(pthOld, _ID, Task("Mend"))
    assert lstLost == ["Players/B.sav"] and blnCut
    assert backup.check(objNew.pthLocation) == _ID
    assert "world/Players/A.sav" in _inside(objNew.pthLocation)


def _streamed(dicFiles: dict[str, bytes]) -> bytes:
    """A zip that was made while it was sent, so its sizes stand behind each file instead of in front."""

    class OneWay(io.RawIOBase):
        """Takes what is written and cannot go back."""

        def __init__(self) -> None:
            """Nothing yet."""
            self.bytAll = b""

        def writable(self) -> bool:
            """It is only for writing."""
            return True

        def write(self, bytPiece: Any) -> int:
            """Adds a piece."""
            self.bytAll += bytes(bytPiece)
            return len(bytPiece)

    filSent = OneWay()
    with zipfile.ZipFile(filSent, "w", zipfile.ZIP_DEFLATED) as filAll:
        for strName, bytData in dicFiles.items():
            filAll.writestr(strName, bytData)
    return filSent.bytAll


_PLAYER = "MyWorld/Players/" + "0123456789ABCDEF" * 2 + ".sav"
_SHARED = {
    "MyWorld/backup/world/2026.12.28-06.30.00/Level.sav": _NOISE[:700],
    "MyWorld/Level.sav": _NOISE,
    _PLAYER: _NOISE[:9000],
    "MyWorld/holiday.jpg": _NOISE[:500],
}


@pytest.mark.parametrize("fncPack", [_zip, _streamed])
def test_the_rest_of_a_damaged_zip_with_a_world_is_saved(tmp_path: Path, fncPack: Callable[..., bytes]) -> None:
    """Somebody's zip was cut off in the middle of its last file. The world in it comes back, whoever packed it."""
    pthOld = tmp_path / "from a friend.zip"
    bytAll = fncPack(_SHARED)
    pthOld.write_bytes(bytAll[: bytAll.index(b"holiday.jpg") + 60])
    with pytest.raises(sources.DamagedZip):
        sources.from_path(pthOld)
    pthNew, lstLost, blnCut = mending.rescue(pthOld)
    assert (pthNew.name, lstLost, blnCut) == ("from a friend (1).zip", [], True)
    assert _inside(pthNew) == {strName: _SHARED[strName] for strName in ("MyWorld/Level.sav", _PLAYER)}
    sources.fetch(sources.from_path(pthNew), tmp_path / "world")
    assert (tmp_path / "world/Level.sav").read_bytes() == _NOISE
    # A game's own older copy is never taken for the world.
    pthOld.write_bytes(bytAll[: bytAll.index(b"MyWorld/Level.sav") + 900])
    with pytest.raises(backup.BackupError, match="can no longer be read in this zip"):
        mending.rescue(pthOld)
    assert sorted(pthOne.name for pthOne in tmp_path.glob("*.*")) == ["from a friend (1).zip", "from a friend.zip"]


def test_one_spoiled_player_does_not_cost_the_world(tmp_path: Path) -> None:
    """The damage is found when the zip is chosen, and named afterwards. A password is no damage."""
    pthOld = tmp_path / "w.zip"
    pthOld.write_bytes(_spoiled(_zip(_SHARED), _PLAYER))
    with pytest.raises(sources.DamagedZip):
        sources.from_path(pthOld)
    _pthNew, lstLost, blnCut = mending.rescue(pthOld)
    assert mending.lost_words(lstLost, blnCut) == f"Lost: {_PLAYER}."
    pthOld.write_bytes(_locked(_zip(_SHARED)))
    with pytest.raises(sources.SaveError, match="password") as excSaid:
        sources.from_path(pthOld)
    assert not isinstance(excSaid.value, sources.DamagedZip)


def test_without_its_world_nothing_is_saved(tmp_path: Path) -> None:
    """A backup without a readable world is no use to anybody."""
    pthOld = tmp_path / "palworld-20261230-040506-auto.zip"
    pthOld.write_bytes(_spoiled(_WHOLE, "world/Level.sav"))
    with pytest.raises(backup.BackupError, match="can no longer be read"):
        mending.mend(pthOld, _ID, Task("Mend"))
    pthOld.write_bytes(b"")
    with pytest.raises(backup.BackupError):
        mending.mend(pthOld, _ID, Task("Mend"))
    assert [pthOne.name for pthOne in tmp_path.iterdir()] == [pthOld.name]
