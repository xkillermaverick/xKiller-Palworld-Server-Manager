"""Settings of what is downloaded and kept up to date."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class ServerUpdateSettings:
    """When to look for a new version of the server."""

    dblCheckHours: float = 2.0
    blnInstall: bool = True
    intWarnMinutes: int = 10
    # A new Palworld usually needs a new PalDefender, so they are updated together.
    blnGuardToo: bool = True
    # No new version until this is turned off, not even by hand.
    blnStay: bool = False
    # A new version has to run on a copy of the server first, with its world and its mods.
    blnTryFirst: bool = False
    # Look once more right before the server starts, so nobody finds an old one.
    blnAtStart: bool = False
    # Another server on this computer that has the new version already gives it on, so Steam sends it once.
    blnFromHere: bool = True
    # How many older versions stay on the disk to go back to.
    intKeepVersions: int = 1
    # Steam gives older servers only to an account that owns the game. The password is never here.
    strSteamAccount: str = ""


@dataclass(slots=True)
class AddonUpdateSettings:
    """What to do with a new version of an add-on."""

    blnInstall: bool = False


@dataclass(slots=True)
class ModStoreSettings:
    """Which websites with mods are used, and what happens with new versions. Each one is off until it is chosen."""

    blnNexus: bool = False
    blnThunder: bool = False
    blnLook: bool = True
    blnInstall: bool = False
    # A new version of a mod has to run on a copy of the server first.
    blnTryFirst: bool = False
    # Sets of mods to switch between: a name, and what is on in it.
    dicSets: dict[str, list[str]] = field(default_factory=dict)


@dataclass(slots=True)
class TransferSettings:
    """How downloads and uploads are moved."""

    strFolder: str = ""
    intAtOnce: int = 3
    intKbPerSecond: int = 0


@dataclass(slots=True)
class PieceUpdateSettings:
    """What to do with new versions of the packages this app uses."""

    # Which Python runs the finished program: the newer one that works, the one that came along, or the computer's own.
    strPython: str = "newest"
    blnInstall: bool = False
