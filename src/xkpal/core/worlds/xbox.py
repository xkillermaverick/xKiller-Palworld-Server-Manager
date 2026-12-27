"""Reads and writes the worlds of the Xbox app (Game Pass) on this PC.

The Xbox app keeps no normal files. Each part of a world is a "container": a folder with a random name, a small list
called `container.<number>`, and the data under another random name. `containers.index` says which container is which.
The parts are named after the files they would be, such as `<world>-Level` or `<world>-Players-<player>`.

The layout was worked out by the people behind XGP-save-extractor and palworld-xgp-import.
"""

from __future__ import annotations

import os
import re
import shutil
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from xkpal.core.files import write_atomic
from xkpal.core.worlds.people import LEVEL, LOCAL, META, OPTIONS, PLAYERS
from xkpal.core.worlds.savefile import SaveError

INDEX = "containers.index"
_PACKAGE = "PocketpairInc.Palworld_ad4psfrxyesvt"
_ACCOUNT = re.compile(r"[0-9A-F]{16}_[0-9A-F]{32}", re.IGNORECASE)
_VERSION = 14
_LIST_VERSION = 4
_NAME_LENGTH = 64
# New on this PC, and not in the cloud yet.
_NEW = 5
_YEAR_1601 = datetime(1601, 1, 1, tzinfo=UTC)
_FILES = {
    "level": LEVEL,
    # Big worlds are written under this name.
    "level-01": LEVEL,
    "levelmeta": META,
    "localdata": LOCAL,
    "worldoption": OPTIONS,
}


class _Reader:
    """Reads one thing after the other."""

    def __init__(self, bytData: bytes) -> None:
        """Starts at the beginning."""
        self.bytData = bytData
        self.intAt = 0

    def take(self, intSize: int) -> bytes:
        """Some bytes."""
        bytPart = self.bytData[self.intAt : self.intAt + intSize]
        if intSize < 0 or len(bytPart) != intSize:
            raise SaveError("The Xbox app's list of saves is damaged.")
        self.intAt += intSize
        return bytPart

    def number(self, intSize: int = 4) -> int:
        """A whole number."""
        return int.from_bytes(self.take(intSize), "little")

    def text(self, intLength: int | None = None) -> str:
        """A text, with its length in front or with a fixed length."""
        if intLength is None:
            # Kept exactly as it is, because the list is written again.
            return self.take(self.number() * 2).decode("utf-16-le", "replace")
        return self.take(intLength * 2).decode("utf-16-le", "replace").rstrip("\0")


def _text(strText: str) -> bytes:
    """A text with its length in front."""
    bytText = strText.encode("utf-16-le")
    return (len(bytText) // 2).to_bytes(4, "little") + bytText


def _folder(bytId: bytes) -> str:
    """The folder or file name that belongs to an ID."""
    return uuid.UUID(bytes_le=bytId).hex.upper()


def _clock(dtmAt: datetime) -> int:
    """A time the way Windows counts it."""
    return int((dtmAt - _YEAR_1601).total_seconds() * 10_000_000)


def when(intTime: int) -> float:
    """A time from the list, the way everybody else counts it."""
    return intTime / 10_000_000 + _YEAR_1601.timestamp()


@dataclass(slots=True)
class Container:
    """One part of a world."""

    strName: str
    strCloud: str
    intNumber: int
    intFlags: int
    bytId: bytes
    intTime: int
    intSize: int

    def written(self) -> bytes:
        """The part as it stands in the list."""
        return b"".join(
            (
                _text(self.strName) * 2,
                _text(self.strCloud),
                self.intNumber.to_bytes(1, "little"),
                self.intFlags.to_bytes(4, "little"),
                self.bytId,
                self.intTime.to_bytes(8, "little"),
                bytes(8),
                self.intSize.to_bytes(8, "little"),
            )
        )


@dataclass(slots=True)
class Index:
    """The list of everything one Xbox account has saved in Palworld on this PC."""

    pthFolder: Path
    strDisplay: str = ""
    strPackage: str = ""
    intTime: int = 0
    intFlags: int = 0
    strId: str = ""
    bytRest: bytes = bytes(8)
    lstContainers: list[Container] = field(default_factory=list)

    def written(self) -> bytes:
        """The list as the Xbox app reads it."""
        return b"".join(
            (
                _VERSION.to_bytes(4, "little"),
                len(self.lstContainers).to_bytes(4, "little"),
                _text(self.strDisplay),
                _text(self.strPackage),
                self.intTime.to_bytes(8, "little"),
                self.intFlags.to_bytes(4, "little"),
                _text(self.strId),
                self.bytRest,
                *(objOne.written() for objOne in self.lstContainers),
            )
        )

    def data(self, objOne: Container) -> Path:
        """Where the data of a part is."""
        pthPart = self.pthFolder / _folder(objOne.bytId)
        try:
            objReader = _Reader((pthPart / f"container.{objOne.intNumber}").read_bytes())
        except OSError as excWhy:
            raise SaveError(
                "The Xbox app has not finished downloading this world. Open Palworld once, close it, and try again."
            ) from excWhy
        if objReader.number() != _LIST_VERSION or objReader.number() < 1:
            raise SaveError("The Xbox app saves in a way this app does not know yet.")
        objReader.text(_NAME_LENGTH)
        lstThere = [pthPart / _folder(objReader.take(16)) for _ in range(2)]
        for pthFile in reversed(lstThere):
            # The first name is the one in the cloud, the second the one on this PC. Often both are the same.
            if pthFile.is_file():
                return pthFile
        raise SaveError("A part of this world is missing. Open Palworld once, close it, and try again.")


def read_index(pthFolder: Path) -> Index:
    """Reads the list of an account."""
    try:
        objReader = _Reader((pthFolder / INDEX).read_bytes())
    except OSError as excWhy:
        raise SaveError(f"The Xbox app's list of saves cannot be read: {excWhy.strerror}") from excWhy
    if objReader.number() != _VERSION:
        raise SaveError("The Xbox app saves in a way this app does not know yet.")
    intCount = objReader.number()
    objIndex = Index(
        pthFolder,
        objReader.text(),
        objReader.text(),
        objReader.number(8),
        objReader.number(),
        objReader.text(),
        objReader.take(8),
    )
    for _ in range(intCount):
        strName = objReader.text()
        objReader.text()
        objOne = Container(
            strName,
            objReader.text(),
            objReader.number(1),
            objReader.number(),
            objReader.take(16),
            objReader.number(8),
            0,
        )
        objReader.take(8)
        objOne.intSize = objReader.number(8)
        objIndex.lstContainers.append(objOne)
    return objIndex


def accounts() -> list[Path]:
    """The folders of all Xbox accounts that played Palworld on this PC."""
    strLocal = os.environ.get("LOCALAPPDATA", "")
    if not strLocal:
        return []
    pthRoot = Path(strLocal) / "Packages" / _PACKAGE / "SystemAppData" / "wgs"
    try:
        return sorted(
            pthFolder
            for pthFolder in pthRoot.iterdir()
            if _ACCOUNT.fullmatch(pthFolder.name) and (pthFolder / INDEX).is_file()
        )
    except OSError:
        return []


def _file_for(strPart: str) -> str:
    """The normal file for a part of a world. Empty for parts nobody needs, such as the game's own old copies."""
    if strFile := _FILES.get(strPart.lower()):
        return strFile
    strFront, _strDash, strPlayer = strPart.partition("-")
    if strFront.lower() == PLAYERS.lower() and re.fullmatch(r"[0-9A-Fa-f]{32}(_dps)?", strPlayer):
        return f"{PLAYERS}/{strPlayer}.sav"
    return ""


def worlds(objIndex: Index) -> dict[str, list[tuple[str, Container]]]:
    """All worlds in a list: the world's ID, and its parts with the normal file for each."""
    dicWorlds: dict[str, list[tuple[str, Container]]] = {}
    for objOne in objIndex.lstContainers:
        strWorld, _strDash, strPart = objOne.strName.rstrip("\0").partition("-")
        if strFile := _file_for(strPart):
            dicWorlds.setdefault(strWorld, []).append((strFile, objOne))
    return {
        strWorld: lstParts for strWorld, lstParts in dicWorlds.items() if any(strFile == LEVEL for strFile, _ in lstParts)
    }


def take_out(objIndex: Index, strWorld: str, pthTarget: Path) -> None:
    """Copies a world out of the Xbox app into a normal folder."""
    lstParts = worlds(objIndex).get(strWorld)
    if not lstParts:
        raise SaveError("This world is no longer in the Xbox app.")
    for strFile, objOne in lstParts:
        pthFile = pthTarget / strFile
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(objIndex.data(objOne), pthFile)


def _parts(pthWorld: Path) -> Iterator[tuple[str, Path]]:
    """The parts a normal world folder turns into."""
    for strFile in (LEVEL, META, LOCAL, OPTIONS):
        if (pthWorld / strFile).is_file():
            yield strFile.removesuffix(".sav"), pthWorld / strFile
    for pthFile in sorted((pthWorld / PLAYERS).glob("*.sav")):
        yield f"{PLAYERS}-{pthFile.stem}", pthFile


def keep_copy(pthAccount: Path, pthTarget: Path) -> None:
    """Copies everything of one account to another place, before something is added."""
    try:
        shutil.copytree(pthAccount, pthTarget)
    except (OSError, shutil.Error) as excWhy:
        raise SaveError(f"The Xbox app's saves could not be backed up first, so nothing was changed. {excWhy}") from excWhy


def put_in(objIndex: Index, pthWorld: Path, strWorld: str) -> None:
    """Adds a normal world to the Xbox app as a new world. What is there already stays as it is.

    The list is written last, so when something goes wrong before, the Xbox app never knows about it.
    """
    if any(objOne.strName.partition("-")[0].upper() == strWorld.upper() for objOne in objIndex.lstContainers):
        raise SaveError("The Xbox app already has a world with this ID.")
    if not (pthWorld / LEVEL).is_file():
        raise SaveError("There is no world in this folder.")
    intNow = _clock(datetime.now(UTC))
    lstMade: list[Path] = []
    lstNew: list[Container] = []
    try:
        for strPart, pthFile in _parts(pthWorld):
            bytId, bytData = uuid.uuid4().bytes_le, uuid.uuid4().bytes_le
            pthPart = objIndex.pthFolder / _folder(bytId)
            pthPart.mkdir()
            lstMade.append(pthPart)
            shutil.copyfile(pthFile, pthPart / _folder(bytData))
            bytList = b"".join(
                (
                    _LIST_VERSION.to_bytes(4, "little"),
                    (1).to_bytes(4, "little"),
                    "Data".encode("utf-16-le").ljust(_NAME_LENGTH * 2, b"\0"),
                    bytes(16),
                    bytData,
                )
            )
            (pthPart / "container.1").write_bytes(bytList)
            lstNew.append(Container(f"{strWorld}-{strPart}", "", 1, _NEW, bytId, intNow, pthFile.stat().st_size))
        objIndex.lstContainers.extend(lstNew)
        objIndex.intTime = intNow
        write_atomic(objIndex.pthFolder / INDEX, objIndex.written())
    except OSError as excWhy:
        for pthPart in lstMade:
            shutil.rmtree(pthPart, ignore_errors=True)
        raise SaveError(f"The world could not be added to the Xbox app: {excWhy.strerror}") from excWhy
