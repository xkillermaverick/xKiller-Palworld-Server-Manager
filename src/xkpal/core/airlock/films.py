"""Goes through a video box by box, without playing it.

A video can point at other files and addresses, carry files inside, and say where it was filmed. The first two are
refused. What says where and with what it was filmed is overwritten with nothing, in place, so no part of the video
moves and it plays as before.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from . import AirlockError

DAMAGED = "This video is damaged."
OUTSIDE = "This video wants to load something from elsewhere, so it was not added."
CARRIES = "This video has other files packed inside, so it was not added."
# More boxes than this are only found in files that are made to keep a program busy.
MOST_BOXES = 200_000


def clean(pthFile: Path, strEnding: str) -> bool:
    """Checks a video and clears its hidden details. Says if there were any."""
    with pthFile.open("r+b") as filFilm:
        intSize = filFilm.seek(0, 2)
        return _Webm(filFilm, intSize).clean() if strEnding == ".webm" else _Mp4(filFilm, intSize).clean()


# MP4 and MOV

_TOP = {b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide", b"moof", b"mfra", b"sidx", b"ssix", b"styp", b"meta", b"uuid"}
_TOP |= {b"pnot", b"PICT", b"prft", b"emsg", b"udta"}
# Boxes with more boxes in them, and how many bytes stand before the first one.
_INSIDE = {b"moov": 0, b"trak": 0, b"mdia": 0, b"minf": 0, b"dinf": 0, b"dref": 8, b"mvex": 0}
# Notes on the place, the camera and the maker.
_NOTES = {b"udta", b"meta", b"uuid", b"pnot", b"PICT"}


class _Mp4:
    """An MP4 or MOV video."""

    def __init__(self, filFilm: BinaryIO, intSize: int) -> None:
        """Nothing is read yet."""
        self._filFilm, self._intSize = filFilm, intSize
        self._intBoxes, self._blnCleared, self._intTracks = 0, False, 0

    def clean(self) -> bool:
        """Goes through all of it."""
        blnIndex = False
        for bytName, intAt, intBody, intEnd in self._boxes(0, self._intSize):
            if bytName not in _TOP:
                raise AirlockError(DAMAGED)
            blnIndex |= bytName == b"moov"
            if bytName == b"moov":
                self._look(intBody, intEnd)
            elif bytName in _NOTES:
                self._forget(intAt, intBody, intEnd)
        if not blnIndex or not self._intTracks:
            raise AirlockError(DAMAGED)
        return self._blnCleared

    def _boxes(self, intFrom: int, intTo: int) -> Iterator[tuple[bytes, int, int, int]]:
        """Each box with its name, where it begins, where its contents begin, and where it ends."""
        intAt = intFrom
        while intAt + 8 <= intTo:
            self._intBoxes += 1
            self._filFilm.seek(intAt)
            bytHead = self._filFilm.read(16)
            intLong, bytName, intBody = int.from_bytes(bytHead[:4]), bytHead[4:8], intAt + 8
            if intLong == 1:
                intLong, intBody = int.from_bytes(bytHead[8:16]), intAt + 16
            elif intLong == 0:
                # Up to the end. In the middle of a file that is a row of zeros some cameras close a list with.
                if intFrom:
                    return
                intLong = intTo - intAt
            if intAt + intLong > intTo or intLong < intBody - intAt or self._intBoxes > MOST_BOXES:
                raise AirlockError(DAMAGED)
            yield bytName, intAt, intBody, intAt + intLong
            intAt += intLong

    def _look(self, intFrom: int, intTo: int, intDeep: int = 0) -> None:
        """Goes through the index of the video."""
        for bytName, intAt, intBody, intEnd in self._boxes(intFrom, intTo):
            if bytName in (b"rmra", b"rmda", b"cmov"):
                raise AirlockError(OUTSIDE)
            if bytName in _NOTES:
                self._forget(intAt, intBody, intEnd)
            elif bytName == b"trak" and self._kind(intBody, intEnd) not in (b"vide", b"soun"):
                # Phones write the place down again for every second, in a track of its own.
                self._forget(intAt, intBody, intEnd)
            elif bytName in _INSIDE and intDeep < 8:
                self._intTracks += bytName == b"trak"
                self._look(intBody + _INSIDE[bytName], intEnd, intDeep + 1)
            elif bytName in (b"url ", b"urn ", b"alis", b"rsrc", b"cios"):
                self._filFilm.seek(intBody)
                # The lowest bit says that the pictures are in this very file.
                if not self._filFilm.read(4)[-1:] or not self._bit(intBody):
                    raise AirlockError(OUTSIDE)

    def _bit(self, intBody: int) -> int:
        """The lowest bit of the flags of a box."""
        self._filFilm.seek(intBody + 3)
        return self._filFilm.read(1)[0] & 1

    def _kind(self, intFrom: int, intTo: int) -> bytes:
        """What a track holds: pictures, sound or something else."""
        for bytName, _intAt, intBody, intEnd in self._boxes(intFrom, intTo):
            if bytName == b"mdia":
                for bytInner, _intStart, intInner, _intStop in self._boxes(intBody, intEnd):
                    if bytInner == b"hdlr":
                        self._filFilm.seek(intInner + 8)
                        return self._filFilm.read(4)
        return b""

    def _forget(self, intAt: int, intBody: int, intEnd: int) -> None:
        """Turns a box into free room, with nothing in it."""
        self._filFilm.seek(intAt + 4)
        self._filFilm.write(b"free")
        self._filFilm.seek(intBody)
        _blank(self._filFilm, intEnd - intBody)
        self._blnCleared = True


def _blank(filFilm: BinaryIO, intMany: int) -> None:
    """Writes that many zeros."""
    bytZeros = bytes(65536)
    while intMany > 0:
        filFilm.write(bytZeros[:intMany])
        intMany -= len(bytZeros)


# WebM

_HEAD, _SEGMENT, _CLUSTER = 0x1A45DFA3, 0x18538067, 0x1F43B675
_ATTACHMENTS, _TAGS, _TRACKS, _INFO, _DOCTYPE = 0x1941A469, 0x1254C367, 0x1654AE6B, 0x1549A966, 0x4282
_KNOWN = {_CLUSTER, _TAGS, _TRACKS, _INFO, 0x114D9B74, 0x1C53BB6B, 0x1043A770, 0xEC, 0xBF}
# In the part about the file: its name, the names of those before and after it, and its title.
_NAMES = {0x7384, 0x3C83AB, 0x3E83BB, 0x7BA9}


class _Webm:
    """A WebM video."""

    def __init__(self, filFilm: BinaryIO, intSize: int) -> None:
        """Nothing is read yet."""
        self._filFilm, self._intSize, self._intParts = filFilm, intSize, 0

    def _number(self, intAt: int, *, blnWhole: bool) -> tuple[int, int]:
        """A number of one to eight bytes, and how many it took. The first byte says how many there are."""
        self._filFilm.seek(intAt)
        bytHead = self._filFilm.read(8)
        if not bytHead or not bytHead[0]:
            raise AirlockError(DAMAGED)
        intLong = 9 - bytHead[0].bit_length()
        intValue = int.from_bytes(bytHead[:intLong])
        if len(bytHead) < intLong:
            raise AirlockError(DAMAGED)
        if blnWhole:
            return intValue, intLong
        intMost = (1 << 7 * intLong) - 1
        # All bits set means that nobody knew yet how long it would be.
        return -1 if intValue & intMost == intMost else intValue & intMost, intLong

    def _parts(self, intFrom: int, intTo: int) -> Iterator[tuple[int, int, int, int]]:
        """Each part with its name, where it begins, where its contents begin, and where it ends."""
        intAt = intFrom
        while intAt < intTo:
            self._intParts += 1
            intName, intLong = self._number(intAt, blnWhole=True)
            intSize, intMore = self._number(intAt + intLong, blnWhole=False)
            intBody = intAt + intLong + intMore
            intEnd = intTo if intSize < 0 else intBody + intSize
            if intEnd > intTo or self._intParts > MOST_BOXES:
                raise AirlockError(DAMAGED)
            yield intName, intAt, intBody, intEnd
            intAt = intEnd

    def clean(self) -> bool:
        """Goes through all of it."""
        blnTracks = blnCleared = False
        for intName, _intAt, intBody, intEnd in self._parts(0, self._intSize):
            if intName == _HEAD:
                self._check_head(intBody, intEnd)
            elif intName == _SEGMENT:
                for intInner, intStart, intInside, intStop in self._parts(intBody, intEnd):
                    if intInner == _ATTACHMENTS:
                        raise AirlockError(CARRIES)
                    if intInner not in _KNOWN:
                        raise AirlockError(DAMAGED)
                    blnTracks |= intInner == _TRACKS
                    if intInner == _TAGS:
                        self._forget(intStart, intStop)
                        blnCleared = True
                    elif intInner == _INFO:
                        for intNote, intFirst, _intNote, intLast in list(self._parts(intInside, intStop)):
                            if intNote in _NAMES:
                                self._forget(intFirst, intLast)
                                blnCleared = True
            elif intName != 0xEC:
                raise AirlockError(DAMAGED)
        if not blnTracks:
            raise AirlockError(DAMAGED)
        return blnCleared

    def _check_head(self, intFrom: int, intTo: int) -> None:
        """Only WebM and Matroska begin this way."""
        for intName, _intAt, intBody, intEnd in self._parts(intFrom, intTo):
            if intName == _DOCTYPE:
                self._filFilm.seek(intBody)
                if self._filFilm.read(min(intEnd - intBody, 16)).rstrip(b"\0") not in (b"webm", b"matroska"):
                    raise AirlockError(DAMAGED)

    def _forget(self, intAt: int, intEnd: int) -> None:
        """Turns a part into empty room of the same length."""
        intLong = intEnd - intAt
        # One byte for the name, then as many for the length as fit.
        intBytes = min(8, intLong - 1)
        intRest = intLong - 1 - intBytes
        self._filFilm.seek(intAt)
        self._filFilm.write(b"\xec" + ((1 << 7 * intBytes) | intRest).to_bytes(intBytes))
        _blank(self._filFilm, intRest)
