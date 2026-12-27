"""Weighs what was found about a crash and says in plain words what happened and what to do.

Every cause has its own small function. They are asked from the most certain to the least, and the
first one that recognizes its cause gives the answer. Nothing is claimed that was not seen: when the
signs only point somewhere the words say "probably", and when there are none that is said too.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from .. import text
from . import Case, Facts

# Codes Windows gives a program that ended badly, and the ones Linux gives (as the program and as a container says it).
_FAULTS = {
    0xC0000005: "it used memory it may not use",
    0xC0000374: "its memory was damaged",
    0xC00000FD: "it ran in circles",
}
_FAULTS |= {0xC0000409: "it noticed damaged memory", 0x80000003: "it stopped itself on an error"}
_CLOSED = {0x40010004: "Windows was signing out or shutting down", 0xC000013A: "its window was closed"}
_NO_START = {0xC0000135: "a file it needs is missing", 0xC0000142: "one of its files could not start"}
_NO_START |= {0xC000007B: "one of its files is made for another kind of Windows", 127: "a file it needs is missing"}
_UNKNOWN_ORDER = (0xC000001D, -4, 132)
_KILLED, _ASKED, _FELL = (-9, 137), (-15, 143), (-11, 139, -6, 134, -7, 135, -8, 136)

_LITTLE_DISK = 200 * 1024 * 1024
_SOON = 15 * 60

_LOADER = re.compile(r"^(?:ue4ss|dwmapi|xinput1_3|main|lua\d*|palschema)$", re.IGNORECASE)
_GUARD = re.compile(r"^(?:paldefender|palguard|d3d9)$", re.IGNORECASE)
_MISSING = re.compile(r"loading shared libraries: (\S+?):", re.IGNORECASE)
_NO_ROOM = re.compile(r"no space left|not enough space|disk (?:is )?full", re.IGNORECASE)
_NOT_SAVED = re.compile(r"failed (?:save|to save)|SaveGameManager", re.IGNORECASE)
_DAMAGED = re.compile(
    r"corrupt|pak ?file|\.(?:pak|ucas|utoc)\b|bad name index|serial size mismatch|asset registry", re.IGNORECASE
)
_WORLD = re.compile(r"level\.sav|LoadGame|WorldSaveData|PlayerSaveData", re.IGNORECASE)
_PORT = re.compile(r"address already in use|failed to bind", re.IGNORECASE)

Steps = list[list[str]]


@dataclass(frozen=True, slots=True)
class Answer:
    """What one of the functions below recognized."""

    strCause: str
    strTitle: str
    strWhy: str
    lstSteps: Steps


def _marks(objFacts: Facts) -> set[str]:
    """The short words of everything that was found."""
    return {objNote.strMark for objNote in objFacts.lstNotes if objNote.strMark}


def _code(objFacts: Facts) -> int | None:
    """The code the server ended with. Windows gives some of them as negative numbers."""
    if objFacts.intCode is None or not objFacts.blnWindows:
        return objFacts.intCode
    return objFacts.intCode & 0xFFFFFFFF


def _words(objFacts: Facts) -> str:
    """Everything the server said about it."""
    return "\n".join([objFacts.strMessage, *objFacts.lstLog[-40:]])


def _went_down(objFacts: Facts) -> Answer | None:
    """The whole computer went down, so the server did nothing wrong."""
    setMarks = _marks(objFacts)
    lstWorld = ["If something is missing in the world, bring your newest backup back.", "backups"]
    if "power" in setMarks:
        return Answer(
            "power",
            "The computer went off while the server was running",
            "It did not shut down, it just went off: the power was cut, it froze, or somebody held its button. "
            "That was no fault of Palworld.",
            [lstWorld, ["If this happens often, look at the power supply and how warm the computer gets.", ""]],
        )
    if "updates" in setMarks:
        return Answer(
            "updates",
            "Windows restarted for its updates",
            "The server was running when Windows restarted the computer to finish its updates.",
            [
                ["Set the active hours in Windows Update to the time people play.", ""],
                ["Let the server start again by itself.", "automation"],
                lstWorld,
            ],
        )
    return None


def _disk_full(objFacts: Facts) -> Answer | None:
    """There is no room left to write."""
    blnSaid = bool(_NO_ROOM.search(_words(objFacts)))
    if not blnSaid and not 0 <= objFacts.intFreeDisk < _LITTLE_DISK:
        return None
    strLeft = f" {text.size(objFacts.intFreeDisk)} is free." if objFacts.intFreeDisk >= 0 else ""
    return Answer(
        "disk_full",
        "The disk is full",
        f"The server could not write to its disk any more, and Palworld ends itself when it cannot save.{strLeft}",
        [
            ["Free some room, then start the server again.", ""],
            ["Keep fewer backups, or keep them on another disk.", "backups"],
        ],
    )


def _memory(objFacts: Facts) -> Answer | None:
    """Memory ran out."""
    setMarks = _marks(objFacts)
    blnKilled = _code(objFacts) in _KILLED and not objFacts.blnWindows
    blnBig = bool(objFacts.intTotalMemory) and objFacts.intMemory > objFacts.intTotalMemory * 0.75
    if not ("memory" in setMarks or objFacts.blnOutOfMemory or (blnKilled and (blnBig or "tight" in setMarks))):
        return None
    strWhy = "The computer had no memory left for the server."
    if objFacts.intMemory:
        strWhy += f" It was using {text.size(objFacts.intMemory)}"
        strWhy += f" of the {text.size(objFacts.intTotalMemory)} in this computer." if objFacts.intTotalMemory else "."
    if objFacts.dblRan > 3 * 3600:
        strWhy += " Palworld uses more the longer it runs, so regular restarts help."
    return Answer(
        "memory",
        "The server ran out of memory",
        strWhy,
        [
            ["Restart it before that happens: turn on the memory limit.", "automation"],
            ["See what this computer can handle and lower what costs the most.", "tuneup:This computer"],
            ["Close other programs on this computer, or add memory.", ""],
        ],
    )


def _missing_file(objFacts: Facts) -> Answer | None:
    """It cannot even start, because something it needs is not there."""
    mchName, intCode = _MISSING.search(_words(objFacts)), _code(objFacts)
    if mchName is None and (intCode not in _NO_START or objFacts.dblRan > 60):
        return None
    if mchName:
        strWhy = f"The server needs the file {mchName[1]}, which is not on this computer."
    else:
        strWhy = f"The server could not start, because {_NO_START[intCode or 0]}. It can be part of the server, of the system or of a mod."
    lstSteps = [["Let Steam check the server's files with Update or repair.", "server"]]
    if objFacts.lstMods and not mchName:
        lstSteps.append(["Turn your mods off and try again. Mods can need extra files.", "mods"])
    return Answer("missing_file", "A file the server needs is missing", strWhy, lstSteps)


def _window(objFacts: Facts) -> Answer | None:
    """It waits at a window with an error that nobody clicks away."""
    if "window" not in _marks(objFacts):
        return None
    strWhy = f'It says "{objFacts.strMessage}" and waits until somebody presses OK, so nobody can join.'
    lstNew = [strChange for strChange in objFacts.lstChanges if strChange.startswith(("Mod ", "Add-on "))]
    lstGuilty = [
        strMod for strMod in objFacts.lstMods if any(strMod.startswith(strName) for strName in objFacts.lstComplained)
    ]
    if not objFacts.lstMods:
        strWhy += " Files that are damaged or belong to another version cause this."
        return Answer(
            "window",
            "The server waits at an error window",
            strWhy,
            [["Stop the server and let Steam check its files with Update or repair.", "server"]],
        )
    strWhy += " Mods that were made for another version of Palworld often cause this."
    if lstGuilty:
        strWhy += f" {lstGuilty[-1]} also reported an error at this start."
    if lstNew:
        strWhy += f" New since it last ran well: {'; '.join(lstNew[:4])}."
    strFirst = lstGuilty[-1] if lstGuilty else "the newest mod" if lstNew else "your mods"
    return Answer(
        "window",
        "The server waits at an error window",
        strWhy,
        [
            [f"Stop the server and turn {strFirst} off first.", "mods"],
            ["Look for newer versions of your mods.", "mods"],
            ["If it still happens, let Steam check the server's files with Update or repair.", "server"],
        ],
    )


def _stuck(objFacts: Facts) -> Answer | None:
    """It runs but never gets ready to play."""
    if "stuck" not in _marks(objFacts):
        return None
    lstNew = [strChange for strChange in objFacts.lstChanges if strChange.startswith(("Mod ", "Add-on "))]
    strWhy = "The program runs, but it does not answer, so nobody can join."
    if lstNew:
        strWhy += f" Probably a mod holds it up. New since it last ran well: {'; '.join(lstNew[:4])}."
        lstSteps = [["Stop the server and turn the newest mod off first.", "mods"]]
    elif objFacts.lstMods:
        strWhy += " A mod that does not fit this version of Palworld can do that, and so can a damaged world."
        lstSteps = [
            ["Stop the server, turn your mods off and try again.", "mods"],
            ["Check the world for damage.", "worldtools"],
        ]
    else:
        strWhy += " A damaged world or a computer with too much to do can cause that."
        lstSteps = [
            ["Check the world for damage.", "worldtools"],
            ["See what this computer can handle.", "tuneup:This computer"],
        ]
    lstSteps.append(["If your world is very large, give it more time.", ""])
    return Answer("stuck", "The server started but never got ready", strWhy, lstSteps)


def _old_processor(objFacts: Facts) -> Answer | None:
    """The processor was given an order it does not know."""
    if _code(objFacts) not in _UNKNOWN_ORDER:
        return None
    return Answer(
        "processor",
        "The processor could not run the server",
        "The server used an instruction this processor does not know. Either the processor is too old for this version of "
        "Palworld, or it runs faster than it can bear.",
        [["If the processor or the memory is overclocked, set it back to normal and try again.", ""]],
    )


def _port_taken(objFacts: Facts) -> Answer | None:
    """Another program has its port."""
    if objFacts.dblRan > 120 or not _PORT.search(_words(objFacts)):
        return None
    return Answer(
        "port",
        "Another program was using the server's port",
        "The server could not open the port it needs. Often that is a second copy of the server that is still running.",
        [["Close the other server, or choose another port.", "server"]],
    )


def _guard(objFacts: Facts) -> Answer | None:
    """It happened inside PalDefender."""
    if not any(_GUARD.match(strName) for strName in objFacts.lstModules[:4]):
        return None
    return Answer(
        "paldefender",
        "PalDefender was part of the crash",
        "The server failed while it was running PalDefender's code. That is common right after Palworld was updated and "
        "PalDefender was not.",
        [["Update PalDefender, or run without it until a new version is out.", "paldefender"]],
    )


def _mod(objFacts: Facts) -> Answer | None:
    """It happened inside a mod, or soon after one was added."""
    if not objFacts.lstMods:
        return None
    lstNear = [
        strMod
        for strMod in objFacts.lstMods
        if any(
            len(strName) > 3 and strName.casefold() in strMod.casefold().replace(" ", "")
            for strName in objFacts.lstModules[:6]
        )
    ]
    blnInside = bool(lstNear) or any(_LOADER.match(strName) for strName in objFacts.lstModules[:4])
    lstNew = [strChange for strChange in objFacts.lstChanges if strChange.startswith(("Mod ", "Add-on "))]
    if not blnInside and not (lstNew and objFacts.dblRan < 3600):
        return None
    if lstNear:
        strTitle, strWhy = f"{lstNear[0]} was part of the crash", f"The server failed while it was running {lstNear[0]}."
    elif blnInside:
        strTitle, strWhy = "A mod was part of the crash", "The server failed while it was running code of a mod."
    else:
        strTitle = "Probably a mod"
        strWhy = "Nothing names a mod, but the server ran well before and failed soon after your mods changed."
    if lstNew:
        strWhy += f" New since it last ran well: {'; '.join(lstNew[:4])}."
    elif blnInside and not lstNear:
        strWhy += " Mods often stop working after Palworld was updated, until their authors update them."
    lstSteps = [["Turn the newest mod off first and start the server. If it stays up, that was the one.", "mods"]]
    if not lstNew:
        lstSteps = [
            ["Look for newer versions of your mods.", "mods"],
            ["Turn half of them off, and go on until it stays up.", "mods"],
        ]
    return Answer("mod", strTitle, strWhy, lstSteps)


def _not_saved(objFacts: Facts) -> Answer | None:
    """It could not write the world."""
    if not _NOT_SAVED.search(objFacts.strMessage or _words(objFacts)):
        return None
    return Answer(
        "not_saved",
        "The world could not be saved",
        "Palworld ends itself when it cannot write its save or the copy it keeps beside it. Something held the files, or "
        "the server may not write to that folder.",
        [
            ["Check that the server may write to its folder, under Files and permissions.", "server"],
            ["Do not keep the server in a folder that OneDrive or another program copies all the time.", ""],
            ["Check the world for damage before you go on.", "worldtools"],
        ],
    )


def _bad_world(objFacts: Facts) -> Answer | None:
    """It fell over while it read the world."""
    if objFacts.dblRan > _SOON or not _WORLD.search(objFacts.strMessage):
        return None
    return Answer(
        "world",
        "The world could not be read",
        "The server failed while it was loading your world, so a file in it is probably damaged.",
        [["Check and repair the world.", "worldtools"], ["Or bring the last good backup back.", "backups"]],
    )


def _bad_files(objFacts: Facts) -> Answer | None:
    """The files of the server itself are damaged."""
    if not _DAMAGED.search(objFacts.strMessage):
        return None
    return Answer(
        "server_files",
        "The server's own files are damaged",
        "The server could not read one of its own files. That happens after an update that was cut short, and with mods made "
        "for another version.",
        [
            ["Let Steam check the server's files with Update or repair.", "server"],
            ["Look for newer versions of your mods.", "mods"],
        ],
    )


def _hardware(objFacts: Facts) -> Answer | None:
    """The computer itself reported trouble."""
    setMarks = _marks(objFacts)
    if "hardware" in setMarks:
        strWhy = "The computer reported an error in its processor, its memory or a card at the same time."
        strStep = "Set overclocked parts back to normal and test the memory."
    elif "disk" in setMarks:
        strWhy = "The computer had trouble reading or writing a disk at the same time."
        strStep = "Check the disk, and make sure your backups are on another one."
    else:
        return None
    return Answer(
        "hardware", "The computer itself had a problem", strWhy, [[strStep, ""], ["Look at your newest backup.", "backups"]]
    )


def _closed(objFacts: Facts) -> Answer | None:
    """Somebody or something ended it from outside."""
    intCode = _code(objFacts)
    if objFacts.strFolder or objFacts.strMessage:
        return None
    if objFacts.blnWindows and intCode in _CLOSED:
        strWhy = f"The server did not fail. It was closed because {_CLOSED[intCode]}."
    elif not objFacts.blnWindows and intCode in _ASKED:
        strWhy = "The server did not fail. Another program or the system asked it to close."
    elif not objFacts.blnWindows and intCode in _KILLED:
        strWhy = "The server did not fail. Another program or the system ended it at once. No sign of too little memory was found."
    elif objFacts.blnWindows and intCode == 1 and not objFacts.lstNotes and objFacts.dblRan > 60:
        strWhy = "The server left no report, which is what it looks like when it is ended in the Task Manager."
    else:
        return None
    return Answer(
        "closed",
        "Something closed the server",
        strWhy,
        [["Check who can use this computer, and which programs may close others.", ""]],
    )


def _hang(objFacts: Facts) -> Answer | None:
    """It stopped reacting."""
    if "hang" not in _marks(objFacts):
        return None
    return Answer(
        "hang",
        "The server got stuck",
        "It stopped reacting and had to be closed. Too much work at once is the usual reason.",
        [["See what this computer can handle and lower what costs the most.", "tuneup:This computer"]],
    )


def _update(objFacts: Facts) -> Answer | None:
    """It started with a new version of Palworld."""
    strNew = next((strChange for strChange in objFacts.lstChanges if strChange.startswith("Palworld ")), "")
    if not strNew or not (objFacts.strFolder or _fell(objFacts)):
        return None
    lstSteps = [
        ["Let Steam check the server's files with Update or repair.", "server"],
        ["Go back to the version you had before.", "updates:Palworld versions"],
    ]
    if objFacts.lstMods:
        lstSteps.insert(0, ["Turn your mods off until their authors updated them.", "mods"])
    return Answer(
        "update",
        "It began after Palworld was updated",
        f"The server ran well before the update and failed after it. {strNew}.",
        lstSteps,
    )


def _fell(objFacts: Facts) -> bool:
    """Says if the code it ended with is one of a program that broke."""
    intCode = _code(objFacts)
    return intCode in _FAULTS or intCode == 3 if objFacts.blnWindows else intCode in _FELL


def _palworld(objFacts: Facts) -> Answer | None:
    """Palworld itself broke, and nothing points anywhere else."""
    if not (objFacts.strFolder or objFacts.strMessage or _fell(objFacts)):
        return None
    strHow = _FAULTS.get(_code(objFacts) or 0, "") if objFacts.blnWindows else ""
    strWhy = f"Palworld failed by itself{': ' + strHow if strHow else ''}. Nothing points to this computer"
    strWhy += " or to a mod." if objFacts.lstMods else "."
    lstSteps = []
    if objFacts.lstChanges:
        strWhy += f" Changed since it last ran well: {'; '.join(objFacts.lstChanges[:3])}."
        lstSteps.append(["Take back what you changed last, and see if it stays up.", ""])
    lstSteps += [
        ["Let Steam check the server's files with Update or repair.", "server"],
        ["If it happens again at the same place, check the world for damage.", "worldtools"],
        ["Send the crash folder to Pocketpair, so they can fix it.", ""],
    ]
    return Answer("palworld", "Palworld itself failed", strWhy, lstSteps)


_ASK: tuple[Callable[[Facts], Answer | None], ...] = (
    *(_went_down, _window, _disk_full, _memory, _stuck, _missing_file, _old_processor, _port_taken, _guard),
    *(_not_saved, _bad_world, _mod, _bad_files, _hardware, _closed, _hang, _update, _palworld),
)


def _unknown(objFacts: Facts) -> Answer:
    """Nothing was found. That is said honestly."""
    strWhy = "The server left no report, and this computer noticed nothing."
    if objFacts.lstChanges:
        strWhy += f" Changed since it last ran well: {'; '.join(objFacts.lstChanges[:3])}."
    return Answer(
        "unknown",
        "No reason was found",
        strWhy,
        [["Let Steam check the server's files with Update or repair.", "server"], ["Read its last lines under this.", ""]],
    )


def judge(objFacts: Facts) -> Case:
    """The explanation of one crash."""
    objAnswer = next((objFound for fncAsk in _ASK if (objFound := fncAsk(objFacts)) is not None), None) or _unknown(objFacts)
    lstModules = [strName for strName in objFacts.lstModules[:3] if not _LOADER.match(strName)]
    # Numbers change with every crash, so they are left out of what makes two crashes the same.
    strMark = "|".join([objAnswer.strCause, re.sub(r"0x[0-9a-f]+|\d+", "#", objFacts.strMessage)[:120], *lstModules])
    return Case(
        strId=f"{objFacts.dblAt:.0f}",
        dblAt=objFacts.dblAt,
        strCause=objAnswer.strCause,
        strTitle=objAnswer.strTitle,
        strWhy=objAnswer.strWhy,
        lstSteps=objAnswer.lstSteps,
        lstClues=[[objNote.strWhere, objNote.strText] for objNote in objFacts.lstNotes],
        lstChanges=list(objFacts.lstChanges),
        lstLog=list(objFacts.lstLog),
        strFolder=objFacts.strFolder,
        dblRan=objFacts.dblRan,
        strMark=strMark,
    )
