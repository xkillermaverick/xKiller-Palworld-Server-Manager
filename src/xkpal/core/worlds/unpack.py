"""Unpacks the compression Palworld has used for its saves since 2025 (the files marked "PlM").

There is no unpacker for it in Python's own library, and the usual ones are programs that only run on one system.
This one is plain Python, so it works everywhere this app does, and a damaged or hostile file can only end in
`UnpackError`, never in a crash.

It was written from the description of the format in the kraken-decode project by Maddison M (MIT license):
https://github.com/MaddisonM79/kraken-decode/blob/main/docs/FORMAT.md

From the outside in:

- the data is cut into blocks of 256 KiB,
- a block has one or two chunks of 128 KiB,
- a chunk has lists of literals (bytes to copy), commands, and distances to look back,
- each list may be shortened by a Huffman code or by counting repeated bytes.
"""

from __future__ import annotations

from collections.abc import Callable

BLOCK = 0x40000
CHUNK = 0x20000
HALF = 0x10000
MERMAID = 10
_KNOWN_KINDS = {5, 6, 10, 11, 12}
_LONGEST_CODE = 11
_WINDOW = (1 << _LONGEST_CODE) - 1


class UnpackError(Exception):
    """The packed data is damaged, or packed in a way nobody has seen in a save."""


def unpack(bytPacked: bytes, intSize: int, fncShow: Callable[[float], None] | None = None) -> bytearray:
    """Unpacks everything. `intSize` is how long the result has to be."""
    bytOut = bytearray(intSize)
    intFrom = intDone = 0
    try:
        while intDone < intSize:
            intBlock = min(BLOCK, intSize - intDone)
            intFrom = _block(bytPacked, intFrom, bytOut, intDone, intBlock)
            intDone += intBlock
            if fncShow is not None:
                fncShow(intDone / intSize)
    except (IndexError, ValueError) as excWhy:
        raise UnpackError("The packed data ends too early or is damaged.") from excWhy
    if len(bytOut) != intSize or intFrom > len(bytPacked):
        raise UnpackError("The packed data is damaged.")
    return bytOut


def _big(bytData: bytes, intFrom: int, intCount: int) -> int:
    """A number with its largest byte first."""
    if intFrom + intCount > len(bytData):
        raise IndexError
    return int.from_bytes(bytData[intFrom : intFrom + intCount], "big")


def _little(bytData: bytes, intFrom: int, intCount: int) -> int:
    """A number with its smallest byte first."""
    if intFrom + intCount > len(bytData):
        raise IndexError
    return int.from_bytes(bytData[intFrom : intFrom + intCount], "little")


def _take(bytData: bytes, intFrom: int, intCount: int) -> bytes:
    """Exactly this many bytes."""
    if intFrom + intCount > len(bytData):
        raise IndexError
    return bytData[intFrom : intFrom + intCount]


def _block(bytData: bytes, intFrom: int, bytOut: bytearray, intAt: int, intSize: int) -> int:
    """Unpacks one block and returns where the next one starts."""
    intFlags, intKind = bytData[intFrom], bytData[intFrom + 1]
    intFrom += 2
    if intFlags & 0x3F != 0x0C or intKind not in _KNOWN_KINDS:
        raise UnpackError("A block has a header that no save is known to have.")
    if intFlags & 0x40:
        bytOut[intAt : intAt + intSize] = _take(bytData, intFrom, intSize)
        return intFrom + intSize
    if intKind != MERMAID:
        raise UnpackError("This save is packed in a way Palworld is not known to use.")
    intWord = _big(bytData, intFrom, 3)
    intFrom += 3
    intGroup = intWord & 0x3FFFF
    if intGroup == 0x3FFFF:
        if not intWord & 0x40000:
            raise UnpackError("A block has an impossible size.")
        bytOut[intAt : intAt + intSize] = bytData[intFrom : intFrom + 1] * intSize
        return intFrom + 1
    intGroup += 1
    bytGroup = _take(bytData, intFrom, intGroup)
    if intGroup == intSize:
        bytOut[intAt : intAt + intSize] = bytGroup
        return intFrom + intGroup
    intInside = 0
    for intStart in range(0, intSize, CHUNK):
        intChunk = min(CHUNK, intSize - intStart)
        intInside = _chunk(bytGroup, intInside, bytOut, intAt + intStart, intChunk)
    if intInside != intGroup:
        raise UnpackError("A block does not end where it should.")
    return intFrom + intGroup


def _chunk(bytData: bytes, intFrom: int, bytOut: bytearray, intAt: int, intSize: int) -> int:
    """Unpacks one chunk and returns where the next one starts."""
    intWord = _big(bytData, intFrom, 3)
    if not intWord & 0x800000:
        bytPlain, intNext = _list(bytData, intFrom)
        if len(bytPlain) != intSize:
            raise UnpackError("A chunk has the wrong size.")
        bytOut[intAt : intAt + intSize] = bytPlain
        return intNext
    intMode, intBody = intWord >> 19 & 15, intWord & 0x7FFFF
    intFrom += 3
    bytBody = _take(bytData, intFrom, intBody)
    if intBody == intSize and intMode == 0:
        bytOut[intAt : intAt + intSize] = bytBody
    elif intMode > 1:
        raise UnpackError("A chunk keeps its literals in an unknown way.")
    else:
        _matches(bytBody, bytOut, intAt, intSize, blnDifferences=intMode == 0)
    return intFrom + intBody


# Lists of bytes


def _list(bytData: bytes, intFrom: int, intDeep: int = 0) -> tuple[bytes | bytearray, int]:
    """Reads one list of bytes, and says where it ends."""
    intFirst = bytData[intFrom]
    intKind = intFirst >> 4 & 7
    blnShort = bool(intFirst & 0x80)
    if intKind == 0:
        intHead = 2 if blnShort else 3
        intCount = _big(bytData, intFrom, intHead) & (0xFFF if blnShort else 0xFFFFF)
        return _take(bytData, intFrom + intHead, intCount), intFrom + intHead + intCount
    if blnShort:
        intWord = _big(bytData, intFrom, 3)
        intPacked = intWord & 0x3FF
        intCount = intPacked + (intWord >> 10 & 0x3FF) + 1
        intFrom += 3
    else:
        intWord = _big(bytData, intFrom, 5)
        intPacked = intWord & 0x3FFFF
        intCount = (intWord >> 18 & 0x3FFFF) + 1
        intFrom += 5
    if intPacked >= intCount:
        raise UnpackError("A list is longer packed than plain.")
    bytPacked = _take(bytData, intFrom, intPacked)
    if intKind in {2, 4}:
        return _huffman(bytPacked, intCount, blnSix=intKind == 4), intFrom + intPacked
    if intKind == 3 and intDeep < 4:
        return _repeats(bytPacked, intCount, intDeep), intFrom + intPacked
    raise UnpackError("A list is packed in a way no save is known to use.")


class _Bits:
    """Reads single bits, the largest one of each byte first."""

    def __init__(self, bytData: bytes) -> None:
        """Turns the bytes into one long number."""
        self.intLeft = len(bytData) * 8
        self.intAll = int.from_bytes(bytData, "big")

    def take(self, intCount: int) -> int:
        """The next few bits as a number."""
        self.intLeft -= intCount
        if self.intLeft < 0:
            raise IndexError
        return self.intAll >> self.intLeft & ((1 << intCount) - 1)

    def zeros(self) -> int:
        """How many zeros come before the next one. The one is taken too."""
        intRest = self.intAll & ((1 << self.intLeft) - 1)
        if not intRest:
            raise IndexError
        intCount = self.intLeft - intRest.bit_length()
        self.intLeft -= intCount + 1
        return intCount


def _code_lengths(objBits: _Bits) -> dict[int, int]:
    """Reads which byte values a Huffman code has, and how many bits each one takes."""
    if objBits.take(2) != 2:
        raise UnpackError("A Huffman code is described in an unknown way.")
    intLow = objBits.take(2)
    intUsed = objBits.take(8) + 1
    intSpans = 0
    if intUsed < 256:
        intChoices = 2 * min(intUsed, 257 - intUsed)
        intWide = (intChoices - 1).bit_length()
        intShort = (1 << intWide) - intChoices
        intSpans = objBits.take(intWide - 1) if intWide > 1 else 0
        if intSpans >= intShort:
            intSpans = (intSpans << 1 | objBits.take(1)) - intShort
    lstSteps = [objBits.zeros() for _ in range(intUsed)]
    lstSpans = [objBits.zeros() for _ in range(intSpans)]
    lstLengths = []
    intGuess = 30
    for intHigh in lstSteps:
        intRice = intHigh << intLow | objBits.take(intLow)
        intStep = -(intRice + 1 >> 1) if intRice & 1 else intRice >> 1
        intLength = intStep + (intGuess >> 2) + 1
        if not 1 <= intLength <= _LONGEST_CODE:
            raise UnpackError("A Huffman code has an impossible length.")
        lstLengths.append(intLength)
        intGuess += intStep
    lstValues: list[int] = []
    intValue = 0
    blnSkip = bool(intSpans & 1)
    for intWide in lstSpans:
        if blnSkip:
            intValue += (1 << intWide + 1 | objBits.take(intWide + 1)) - 1
        else:
            intTake = 1 << intWide | objBits.take(intWide)
            lstValues.extend(range(intValue, intValue + intTake))
            intValue += intTake
        blnSkip = not blnSkip
        if intValue > 256:
            raise UnpackError("A Huffman code has more than 256 values.")
    lstValues.extend(range(intValue, intValue + intUsed - len(lstValues)))
    if len(lstValues) != intUsed or lstValues[-1] > 255:
        raise UnpackError("A Huffman code has the wrong number of values.")
    return dict(zip(lstValues, lstLengths, strict=True))


def _code_table(dicLengths: dict[int, int]) -> tuple[bytes, bytes]:
    """For each 11 bits that can come next: which byte value they mean, and how many bits it takes."""
    bytValues, bytLengths = bytearray(_WINDOW + 1), bytearray(_WINDOW + 1)
    intCode = intLast = 0
    for intLength, intValue in sorted((intLength, intValue) for intValue, intLength in dicLengths.items()):
        intCode <<= intLength - intLast
        intLast = intLength
        if intCode >> intLength:
            raise UnpackError("A Huffman code is not complete.")
        # The bits arrive with the largest one first, and the window is read from its smallest one.
        intTurned = int(f"{intCode:0{intLength}b}"[::-1], 2)
        intPlaces = 1 << _LONGEST_CODE - intLength
        bytValues[intTurned :: 1 << intLength] = bytes((intValue,)) * intPlaces
        bytLengths[intTurned :: 1 << intLength] = bytes((intLength,)) * intPlaces
        intCode += 1
    if intCode != 1 << intLast:
        raise UnpackError("A Huffman code is not complete.")
    return bytes(bytValues), bytes(bytLengths)


def _huffman(bytPacked: bytes, intCount: int, blnSix: bool) -> bytearray:
    """Unpacks a list whose common bytes were written with fewer bits."""
    objBits = _Bits(bytPacked[:700])
    dicLengths = _code_lengths(objBits)
    tupTable = _code_table(dicLengths)
    intFrom = len(bytPacked[:700]) - objBits.intLeft // 8
    if not blnSix:
        return _three_streams(bytPacked[intFrom:], intCount, tupTable)
    intFirst = _little(bytPacked, intFrom, 3)
    intFrom += 3
    bytFirst = _take(bytPacked, intFrom, intFirst)
    intHalf = intCount + 1 >> 1
    bytOut = _three_streams(bytFirst, intHalf, tupTable)
    bytOut += _three_streams(bytPacked[intFrom + intFirst :], intCount - intHalf, tupTable)
    return bytOut


def _three_streams(bytPacked: bytes, intCount: int, tupTable: tuple[bytes, bytes]) -> bytearray:
    """Three streams of bits take turns: byte 0 is in the first, byte 1 in the second, byte 2 in the third."""
    intFirst = _little(bytPacked, 0, 2)
    bytShared = bytPacked[2 + intFirst :]
    bytOut = bytearray(intCount)
    bytOut[0::3] = _stream(_take(bytPacked, 2, intFirst), (intCount + 2) // 3, tupTable)
    bytOut[1::3] = _stream(bytShared[::-1], (intCount + 1) // 3, tupTable)
    bytOut[2::3] = _stream(bytShared, intCount // 3, tupTable)
    return bytOut


def _stream(bytPacked: bytes, intCount: int, tupTable: tuple[bytes, bytes]) -> bytearray:
    """Reads this many codes from one stream of bits."""
    bytValues, bytLengths = tupTable
    bytOut = bytearray(intCount)
    intBits = intHave = intFrom = 0
    # Zeros at the end let the last codes look a little too far. They are counted, so a short stream is still noticed.
    bytPacked = bytes(bytPacked) + bytes(8)
    for intAt in range(intCount):
        if intHave < _LONGEST_CODE:
            intBits |= int.from_bytes(bytPacked[intFrom : intFrom + 6], "little") << intHave
            intFrom += 6
            intHave += 48
        intWindow = intBits & _WINDOW
        bytOut[intAt] = bytValues[intWindow]
        intLength = bytLengths[intWindow]
        intBits >>= intLength
        intHave -= intLength
    if intFrom * 8 - intHave > (len(bytPacked) - 8) * 8:
        raise UnpackError("A Huffman list ends too early.")
    return bytOut


def _repeats(bytPacked: bytes, intCount: int, intDeep: int) -> bytearray:
    """Unpacks a list in which repeated bytes were counted. The commands are read from the end."""
    if not bytPacked:
        raise IndexError
    if len(bytPacked) == 1:
        return bytearray(bytPacked * intCount)
    if bytPacked[0] == 0:
        bytLiterals: bytes | bytearray = bytPacked
        intLiteral = 1
        intStop = None
    else:
        bytLiterals, intStop = _list(bytPacked, 0, intDeep + 1)
        intLiteral = 0
    intEnd = len(bytPacked)
    bytOut = bytearray()
    bytFill = b"\0"
    while intEnd > (intLiteral if intStop is None else intStop):
        intEnd -= 1
        intCommand = bytPacked[intEnd]
        intCopy = intFill = 0
        if intCommand >= 0x30:
            intCopy, intFill = 15 - (intCommand & 15), intCommand >> 4
        elif intCommand == 0:
            intCopy = 15
        elif intCommand == 1:
            bytFill = _take(bytes(bytLiterals), intLiteral, 1)
            intLiteral += 1
        else:
            intEnd -= 1
            if intEnd < 0:
                raise IndexError
            intSecond = bytPacked[intEnd]
            if intCommand >= 0x10:
                intValue = (intCommand << 8 | intSecond) - 0x1000
                intCopy, intFill = intValue & 63, intValue >> 6
            elif intCommand >= 9:
                intFill = ((intCommand - 9 << 8 | intSecond) + 1) * 128
            else:
                intCopy = ((intCommand - 2 << 8 | intSecond) + 1) * 64
        if intCopy:
            if intLiteral + intCopy > len(bytLiterals):
                raise IndexError
            bytOut += bytLiterals[intLiteral : intLiteral + intCopy]
            intLiteral += intCopy
        if intFill:
            bytOut += bytFill * intFill
        if len(bytOut) > intCount:
            raise UnpackError("A list of repeats is too long.")
    if len(bytOut) != intCount:
        raise UnpackError("A list of repeats has the wrong length.")
    return bytOut


# Matches


def _far_offsets(bytBody: bytes, intFrom: int, intCount: int) -> tuple[list[int], int]:
    """Reads distances of three or four bytes."""
    lstOffsets = []
    for _ in range(intCount):
        intOffset = _little(bytBody, intFrom, 3)
        intFrom += 3
        if intOffset >= 0xC00000:
            intOffset += bytBody[intFrom] << 22
            intFrom += 1
        lstOffsets.append(intOffset)
    return lstOffsets, intFrom


def _matches(bytBody: bytes, bytOut: bytearray, intAt: int, intSize: int, blnDifferences: bool) -> None:
    """Rebuilds a chunk by copying new bytes and bytes that were seen before."""
    intFrom = 0
    intStart = intAt
    if intAt == 0:
        bytOut[:8] = _take(bytBody, 0, 8)
        intFrom, intStart = 8, 8
    bytLiterals, intFrom = _list(bytBody, intFrom)
    bytCommands, intFrom = _list(bytBody, intFrom)
    intSplit = len(bytCommands)
    if intSize > HALF:
        intSplit = _little(bytBody, intFrom, 2)
        intFrom += 2
        if intSplit > len(bytCommands):
            raise UnpackError("A chunk is split in the wrong place.")
    intNear = _little(bytBody, intFrom, 2)
    intFrom += 2
    if intNear == 0xFFFF:
        bytHigh, intFrom = _list(bytBody, intFrom)
        bytLow, intFrom = _list(bytBody, intFrom)
        lstNear = [intHigh << 8 | intLow for intHigh, intLow in zip(bytHigh, bytLow, strict=True)]
    else:
        bytNear = _take(bytBody, intFrom, intNear * 2)
        lstNear = [intLow | intHigh << 8 for intLow, intHigh in zip(bytNear[::2], bytNear[1::2], strict=True)]
        intFrom += intNear * 2
    intCounts = _little(bytBody, intFrom, 3)
    intFrom += 3
    lstCounts = [intCounts >> 12, intCounts & 0xFFF]
    for intHalf in (0, 1):
        if lstCounts[intHalf] == 0xFFF:
            lstCounts[intHalf] = _little(bytBody, intFrom, 2)
            intFrom += 2
    lstFar = []
    for intCount in lstCounts:
        lstOffsets, intFrom = _far_offsets(bytBody, intFrom, intCount)
        lstFar.append(lstOffsets)
    objRun = _Run(bytOut, bytLiterals, lstNear, bytBody[intFrom:], blnDifferences)
    intMiddle = min(intAt + HALF, intAt + intSize)
    objRun.half(bytCommands[:intSplit], lstFar[0], intAt, intStart, intMiddle)
    if intSize > HALF:
        objRun.half(bytCommands[intSplit:], lstFar[1], intMiddle, intMiddle, intAt + intSize)


class _Run:
    """The lists of one chunk that both halves share, and how far each one was used."""

    def __init__(
        self,
        bytOut: bytearray,
        bytLiterals: bytes | bytearray,
        lstNear: list[int],
        bytLong: bytes,
        blnDifferences: bool,
    ) -> None:
        """Starts at the beginning of every list."""
        self.bytOut = bytOut
        self.bytLiterals = bytLiterals
        self.lstNear = lstNear
        self.bytLong = bytLong
        self.blnDifferences = blnDifferences
        self.intLiteral = self.intNear = self.intLong = 0
        self.intOffset = 8

    def _long(self) -> int:
        """A length that did not fit in a command."""
        intLength = self.bytLong[self.intLong]
        self.intLong += 1
        if intLength > 251:
            intLength += 4 * _little(self.bytLong, self.intLong, 2)
            self.intLong += 2
        return intLength

    def _copy_literals(self, intAt: int, intCount: int) -> None:
        """Copies new bytes. When they are differences, the byte one distance back is added."""
        bytNew = self.bytLiterals[self.intLiteral : self.intLiteral + intCount]
        if len(bytNew) != intCount:
            raise IndexError
        self.intLiteral += intCount
        bytOut = self.bytOut
        if not self.blnDifferences:
            bytOut[intAt : intAt + intCount] = bytNew
            return
        intBack = intAt - self.intOffset
        if intBack < 0:
            raise UnpackError("A save looks back to before its beginning.")
        # Where the distance is shorter than the run, the bytes needed are made on the way.
        for intStart in range(0, intCount, self.intOffset):
            bytPart = bytNew[intStart : intStart + self.intOffset]
            bytOld = bytOut[intBack + intStart : intBack + intStart + len(bytPart)]
            intFrom = intAt + intStart
            bytOut[intFrom : intFrom + len(bytPart)] = bytes(
                [intNew + intOld & 255 for intNew, intOld in zip(bytPart, bytOld, strict=True)]
            )

    def half(self, bytCommands: bytes | bytearray, lstFar: list[int], intBase: int, intAt: int, intEnd: int) -> None:
        """Carries out the commands for one half of a chunk."""
        bytOut, bytLiterals, lstNear = self.bytOut, self.bytLiterals, self.lstNear
        blnDifferences = self.blnDifferences
        intFar = 0
        for intCommand in bytCommands:
            if intCommand >= 24:
                intCount = intCommand & 7
                if intCount:
                    if blnDifferences:
                        intBack = intAt - self.intOffset
                        intLiteral = self.intLiteral
                        if intBack < 0:
                            raise UnpackError("A save looks back to before its beginning.")
                        for intStep in range(intCount):
                            bytOut[intAt + intStep] = bytLiterals[intLiteral + intStep] + bytOut[intBack + intStep] & 255
                        self.intLiteral = intLiteral + intCount
                    else:
                        self._copy_literals(intAt, intCount)
                    intAt += intCount
                intLength = intCommand >> 3 & 15
                if intCommand < 128:
                    self.intOffset = lstNear[self.intNear]
                    self.intNear += 1
            elif intCommand == 0:
                intCount = self._long() + 64
                if intAt + intCount > intEnd:
                    raise UnpackError("A run of new bytes is too long.")
                self._copy_literals(intAt, intCount)
                intAt += intCount
                continue
            elif intCommand == 1:
                intLength = self._long() + 91
                self.intOffset = lstNear[self.intNear]
                self.intNear += 1
            else:
                intLength = self._long() + 29 if intCommand == 2 else intCommand + 5
                self.intOffset = lstFar[intFar] + intAt - intBase
                intFar += 1
            intOffset = self.intOffset
            intBack = intAt - intOffset
            if intBack < 0 or intOffset < 1 or intAt + intLength > intEnd:
                raise UnpackError("A save looks back to before its beginning, or a copy is too long.")
            if intOffset >= intLength:
                bytOut[intAt : intAt + intLength] = bytOut[intBack : intBack + intLength]
            else:
                bytPattern = bytes(bytOut[intBack:intAt])
                bytOut[intAt : intAt + intLength] = (bytPattern * (intLength // intOffset + 1))[:intLength]
            intAt += intLength
        if intAt < intEnd:
            self._copy_literals(intAt, intEnd - intAt)
        elif intAt > intEnd:
            raise UnpackError("A half of a chunk is too long.")
