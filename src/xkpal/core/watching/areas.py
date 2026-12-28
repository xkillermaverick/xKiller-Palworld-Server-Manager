"""Everything that is protected, in one list: what each part does, if it is on, and how to turn it on.

Several features of the app protect something. This list only names them. The page Protection shows it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from ..paths import is_finished

if TYPE_CHECKING:
    from ..engine import Engine

WATCH = "protection_watch"


class State(StrEnum):
    """How one part is doing."""

    ON = "on"
    OFF = "off"
    # It cannot be done here, or there is nothing to protect.
    NOT_HERE = "not here"


@dataclass(frozen=True, slots=True)
class Area:
    """One thing that is protected."""

    strTitle: str
    strWords: str
    # Its picture: an icon of the app and one of the system colors.
    tupBadge: tuple[str, str]
    # The feature that does it, and the choices of the watch that belong to it.
    strFeature: str
    tupChoices: tuple[str, ...] = ()
    # Says why it is not possible here, or nothing.
    fncMissing: Callable[[Engine], str] = lambda _objEngine: ""

    def state(self, objEngine: Engine) -> State:
        """Says if this part is protected now."""
        if self.fncMissing(objEngine):
            return State.NOT_HERE
        blnOn = objEngine.objFeatures.is_on(self.strFeature)
        blnChosen = all(getattr(objEngine.settings.objWatch, strChoice) for strChoice in self.tupChoices)
        return State.ON if blnOn and blnChosen else State.OFF

    def turn_on(self, objEngine: Engine) -> None:
        """Turns this part on. The settings are saved by whoever asked for it."""
        objEngine.settings.dicFeatures[self.strFeature] = True
        for strChoice in self.tupChoices:
            setattr(objEngine.settings.objWatch, strChoice, True)

    def turn_on_alone(self, objEngine: Engine) -> None:
        """Turns only this part on. Without this the first part of the watch would bring all the others with it."""
        if self.strFeature == WATCH and not objEngine.settings.dicFeatures.get(WATCH):
            for objArea in AREAS:
                for strChoice in objArea.tupChoices:
                    setattr(objEngine.settings.objWatch, strChoice, False)
        self.turn_on(objEngine)

    def turn_off(self, objEngine: Engine) -> None:
        """Turns this part off. The watch itself stops with its last part."""
        for strChoice in self.tupChoices:
            setattr(objEngine.settings.objWatch, strChoice, False)
        lstLeft = [strChoice for objArea in AREAS for strChoice in objArea.tupChoices]
        if self.strFeature != WATCH or not any(getattr(objEngine.settings.objWatch, strChoice) for strChoice in lstLeft):
            objEngine.settings.dicFeatures[self.strFeature] = False


def _no_files(objEngine: Engine) -> str:
    """Files can only be watched on the computer they are on."""
    if objEngine.distant:
        return "The server is on another computer. Turn this on in the manager there."
    return "" if objEngine.objLayout is not None else "Choose or install a server first."


def _no_settings(objEngine: Engine) -> str:
    """In a container the settings are written again at every start."""
    if objEngine.settings.objServer.objWay.strWay == "container":
        return "The container writes the settings again at every start, so a change means nothing."
    return _no_files(objEngine)


def _no_site(objEngine: Engine) -> str:
    """A site that is off needs no protection."""
    return "" if objEngine.objFeatures.is_on("site") else "The control panel is off, so nobody can reach it."


def _no_app(_objEngine: Engine) -> str:
    """Whoever runs the app from its source changes the files all the time."""
    return "" if is_finished() else "This copy runs from its source, where you change the files yourself."


AREAS: tuple[Area, ...] = (
    Area(
        "Control ports and traffic",
        "Guessed passwords, strangers and floods.",
        ("radio-tower", "blue"),
        WATCH,
        ("blnGuesses", "blnStrangers", "blnFloods"),
        lambda objEngine: _no_files(objEngine) if objEngine.distant else "",
    ),
    Area("Players", "Names, words and levels you do not want.", ("users", "green"), "player_rules"),
    Area(
        "Programs and mods",
        "Program files, scripts and packages that change or appear.",
        ("cpu", "purple"),
        WATCH,
        ("blnPrograms", "blnStarted", "blnMods"),
        _no_files,
    ),
    Area(
        "Settings and bans",
        "World settings, PalDefender and lifted bans.",
        ("sliders-horizontal", "orange"),
        WATCH,
        ("blnSettings",),
        _no_settings,
    ),
    Area(
        "The world",
        "A world that is gone, damaged, swapped or far smaller.",
        ("globe", "indigo"),
        WATCH,
        ("blnWorld",),
        _no_files,
    ),
    Area("The backups", "Backups that are deleted or changed.", ("archive", "orange"), WATCH, ("blnBackups",), _no_files),
    Area(
        "The control panel",
        "Its accounts, plug-ins and sign-ins from new places.",
        ("key-round", "teal"),
        WATCH,
        ("blnApp", "blnPlaces"),
        _no_site,
    ),
    Area(
        "This app",
        "Its own program files, settings and kept passwords.",
        ("app-window", "blue"),
        WATCH,
        ("blnApp",),
        _no_app,
    ),
    Area("Downloads, uploads and mods", "Every new file is checked for viruses.", ("shield", "green"), "virus_scanner"),
)
