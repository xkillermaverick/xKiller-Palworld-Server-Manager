"""How fast the server runs, through the game engine's own settings file, and what each speed did on this PC."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from . import ini
from .files import read_json, write_atomic, write_json
from .layout import ServerLayout

NET = "/Script/OnlineSubsystemUtils.IpNetDriver"
_EPIC = "/Script/SocketSubsystemEpic.EpicNetDriver"
_PLAYER = "/Script/Engine.Player"
TICK_NAMES = ("NetServerMaxTickRate", "LanServerMaxTickRate")

NORMAL = 60
RATES = (30, 45, 60, 75, 90, 120)
LOWEST, HIGHEST = 10, 240

# The block that hosting companies hand out against rubber-banding, without the parts that only draw pictures.
_RAISED = "104857600"
_NETWORK = (
    (NET, ("MaxClientRate", "MaxInternetClientRate")),
    (_EPIC, ("MaxClientRate", "MaxInternetClientRate")),
    (_PLAYER, ("ConfiguredInternetSpeed", "ConfiguredLanSpeed")),
)


def _whole(raw: str | None) -> int:
    try:
        return int(float(raw or 0))
    except (ValueError, OverflowError):
        return 0


@dataclass(frozen=True, slots=True)
class Tuning:
    # 0 leaves the server at its own 60.
    tick_rate: int = 0
    raised_data: bool = False


def read(text: str) -> Tuning:
    names = {name.lower(): value for name, value in ini.section_values(text, NET).items()}
    data = max(
        _whole(value)
        for section, keys in _NETWORK
        for value in ("0", *(ini.section_values(text, section).get(key) for key in keys))
    )
    return Tuning(_whole(names.get(TICK_NAMES[0].lower())), data > 1_000_000)


def change(text: str, changes: Mapping[str, object]) -> str:
    if "tick_rate" in changes:
        rate = int(changes["tick_rate"])  # type: ignore[call-overload]
        if rate and not LOWEST <= rate <= HIGHEST:
            raise ValueError(f"The server speed must be between {LOWEST} and {HIGHEST}.")
        text = ini.change_section(text, NET, dict.fromkeys(TICK_NAMES, str(rate) if rate else None))
    if "raised_data" in changes:
        value = _RAISED if changes["raised_data"] else None
        for section, keys in _NETWORK:
            text = ini.change_section(text, section, dict.fromkeys(keys, value))
    return text


def misplaced(text: str) -> int:
    """A tick rate that was pasted under the wrong heading, where the engine never looks. 0 when there is none."""
    section, found = "", 0
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
        elif line.lower().startswith(TICK_NAMES[0].lower() + "=") and section not in (NET.lower(), _EPIC.lower()):
            found = _whole(line.partition("=")[2].partition(";")[0])
    return found


def put_right(text: str) -> str:
    """Move a misplaced tick rate to where the engine reads it."""
    rate = misplaced(text)
    kept, section = [], ""
    for line in text.splitlines():
        bare = line.strip()
        if bare.startswith("[") and bare.endswith("]"):
            section = bare[1:-1].strip().lower()
        name = bare.partition("=")[0].strip().lower()
        if name in {item.lower() for item in TICK_NAMES} and section not in (NET.lower(), _EPIC.lower()):
            continue
        kept.append(line)
    text = "\n".join(kept) + "\n"
    if read(text).tick_rate or not LOWEST <= rate <= HIGHEST:
        return text
    return change(text, {"tick_rate": rate})


class EngineConfig:
    """Engine.ini. Changes made while the server runs are kept aside, like those to the world settings."""

    def __init__(self, layout: ServerLayout, waiting_file: Path) -> None:
        self.path = layout.config / "Engine.ini"
        self._server = str(layout.root)
        self._waiting_file = waiting_file
        self.waiting: dict[str, object] = {}
        stored = read_json(waiting_file)
        if isinstance(stored, dict) and stored.get("server") == self._server and isinstance(stored.get("changes"), dict):
            self.waiting = {key: value for key, value in stored["changes"].items() if key in Tuning.__slots__}

    def text(self) -> str:
        try:
            return ini.read_text(self.path)[0]
        except OSError:
            return ""

    def now(self) -> Tuning:
        """What the file says, which is what the next start would use without the waiting changes."""
        return read(self.text())

    def wanted(self) -> Tuning:
        now = self.now()
        return Tuning(
            int(self.waiting.get("tick_rate", now.tick_rate)),  # type: ignore[call-overload]
            bool(self.waiting.get("raised_data", now.raised_data)),
        )

    def hold(self, changes: Mapping[str, object]) -> None:
        now = self.now()
        self.waiting = {key: value for key, value in {**self.waiting, **changes}.items() if getattr(now, key) != value}
        self._store()

    def write(self, changes: Mapping[str, object]) -> None:
        """Write now. Only call this while the server is stopped."""
        try:
            text, encoding = ini.read_text(self.path)
        except FileNotFoundError:
            text, encoding = "", "utf-8"
        else:
            with contextlib.suppress(OSError):
                self.path.with_name("Engine.ini.previous").write_bytes(self.path.read_bytes())
        newline = "\r\n" if "\r\n" in text else "\n"
        new = change(put_right(text) if misplaced(text) else text, {**self.waiting, **changes})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(self.path, new.replace("\n", newline).encode(encoding))
        self.waiting = {}
        self._store()

    def apply_waiting(self) -> None:
        if self.waiting:
            self.write({})

    def discard_waiting(self) -> None:
        self.waiting = {}
        self._store()

    def _store(self) -> None:
        if self.waiting:
            write_json(self._waiting_file, {"server": self._server, "changes": self.waiting})
        else:
            with contextlib.suppress(OSError):
                self._waiting_file.unlink()


@dataclass(slots=True)
class Speed:
    """Averages for one tick rate."""

    tick_rate: int
    readings: int = 0
    fps: float = 0.0
    cpu: float = 0.0
    players: float = 0.0

    @property
    def hours(self) -> float:
        return self.readings * SpeedLog.STEP / 3600


class SpeedLog:
    """Whether 120 beats 60 depends on the PC and the world, so this keeps what really happened at each."""

    STEP = 15.0
    SETTLE = 180.0
    KEEP_EVERY = 300.0

    def __init__(self, path: Path) -> None:
        self._path = path
        self._rows: dict[int, Speed] = {}
        self._last = self._kept = 0.0
        stored = read_json(path)
        for raw in stored if isinstance(stored, list) else ():
            with contextlib.suppress(TypeError, ValueError):
                row = Speed(int(raw["rate"]), int(raw["readings"]), *(float(raw[key]) for key in ("fps", "cpu", "players")))
                if row.readings > 0:
                    self._rows[row.tick_rate] = row

    def note(self, started: float, rate: int, fps: float, cpu: float, players: int, at: float | None = None) -> None:
        """The first minutes after a start are left out, because loading the world is not normal play."""
        at = time.time() if at is None else at
        if at - started < self.SETTLE or 0 <= at - self._last < self.STEP - 0.5 or fps <= 0:
            return
        self._last = at
        row = self._rows.setdefault(rate, Speed(rate))
        row.readings += 1
        row.fps += (fps - row.fps) / row.readings
        row.cpu += (cpu - row.cpu) / row.readings
        row.players += (players - row.players) / row.readings
        if not 0 <= at - self._kept < self.KEEP_EVERY:
            self._kept = at
            self.keep()

    def rows(self) -> list[Speed]:
        return [self._rows[rate] for rate in sorted(self._rows)]

    def keep(self) -> None:
        with contextlib.suppress(OSError):
            write_json(
                self._path,
                [
                    {
                        "rate": row.tick_rate,
                        "readings": row.readings,
                        "fps": round(row.fps, 2),
                        "cpu": round(row.cpu, 2),
                        "players": round(row.players, 2),
                    }
                    for row in self.rows()
                ],
            )

    def clear(self) -> None:
        self._rows.clear()
        with contextlib.suppress(OSError):
            self._path.unlink()
