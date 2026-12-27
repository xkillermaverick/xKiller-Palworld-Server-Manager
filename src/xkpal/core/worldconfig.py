"""The server's world settings, including changes waiting for the next start."""

from __future__ import annotations

import contextlib
import secrets
import string
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from . import catalog, ini
from .files import read_json, write_json
from .layout import ServerLayout


@dataclass(frozen=True, slots=True)
class Connection:
    enabled: bool
    port: int
    password: str

    @property
    def usable(self) -> bool:
        return self.enabled and bool(self.password)


def make_password(length: int = 20) -> str:
    letters = string.ascii_letters + string.digits
    return "".join(secrets.choice(letters) for _ in range(length))


class WorldConfig:
    """The server reads this file once at start and writes its old values back when it closes.

    Changes made while it runs would be lost, so they are kept aside and applied while it is down.
    """

    def __init__(self, layout: ServerLayout, waiting_file: Path) -> None:
        self.layout = layout
        self._waiting_file = waiting_file
        stored = read_json(waiting_file)
        self.waiting: dict[str, str] = {}
        # Set when the waiting values are the whole file, because the one on disk is damaged or has wrong names.
        self.whole = False
        if isinstance(stored, dict) and stored.get("server") == str(layout.root):
            changes = stored.get("changes")
            if isinstance(changes, dict):
                self.waiting = {str(key): str(value) for key, value in changes.items()}
                self.whole = stored.get("whole") is True
        self._cache: tuple[tuple[int, int], Connection] | None = None

    def raw(self, *, include_waiting: bool = True) -> dict[str, str]:
        """Current values. Settings the file leaves out use the server's own defaults."""
        values = {setting.key: setting.default for setting in catalog.SETTINGS}
        values |= self.defaults()
        if include_waiting and self.whole:
            return values | self.waiting
        values |= self.found().values
        return values | self.waiting if include_waiting else values

    def defaults(self) -> dict[str, str]:
        """What the installed version of the server ships with. Newer settings appear here first."""
        try:
            return ini.load(self.layout.default_world_settings)
        except (ini.IniError, OSError):
            return {}

    def found(self) -> ini.Rescue:
        """What the file itself says, even when the server would not be able to read it."""
        try:
            text, _ = ini.read_text(self.layout.world_settings)
        except FileNotFoundError:
            return ini.Rescue()
        return ini.understand(text, {*catalog.BY_KEY, *self.defaults()})

    def replace_all(self, values: Mapping[str, str], *, now: bool) -> None:
        """Make the file hold exactly these values. The old file is kept beside it."""
        self.waiting, self.whole = dict(values), True
        if now:
            self.write({})
        else:
            self._store_waiting()

    def connection(self) -> Connection:
        path = self.layout.world_settings
        try:
            details = path.stat()
        except OSError:
            return Connection(False, 8212, "")
        stamp = (details.st_mtime_ns, details.st_size)
        if self._cache is None or self._cache[0] != stamp:
            # Read as the server reads it: a damaged file means the server runs without a connection.
            try:
                values = ini.load(path)
            except (ini.IniError, OSError):
                values = {}
            by_key = catalog.BY_KEY
            port = catalog.to_python(by_key["RESTAPIPort"], values.get("RESTAPIPort", "8212"))
            self._cache = (
                stamp,
                Connection(
                    values.get("RESTAPIEnabled", "").strip().lower() == "true",
                    int(port),  # type: ignore[arg-type]
                    ini.unquote(values.get("AdminPassword", "")),
                ),
            )
        return self._cache[1]

    def connection_changes(self) -> dict[str, str]:
        """What must change so the app can talk to the server."""
        values = self.raw()
        changes: dict[str, str] = {}
        if values.get("RESTAPIEnabled", "").strip().lower() != "true":
            changes["RESTAPIEnabled"] = "True"
        if not ini.unquote(values.get("AdminPassword", "")):
            changes["AdminPassword"] = ini.quote(make_password())
        return changes

    def hold(self, changes: Mapping[str, str]) -> None:
        """Keep changes for the next start."""
        self.waiting.update(changes)
        if self.whole:
            self._store_waiting()
            return
        on_disk = self.raw(include_waiting=False)
        self.waiting = {key: value for key, value in self.waiting.items() if on_disk.get(key) != value}
        self._store_waiting()

    def write(self, changes: Mapping[str, str]) -> None:
        """Write now. Only call this while the server is stopped."""
        path = self.layout.world_settings
        found = self.found()
        current = {} if self.whole else found.values or self.defaults()
        merged = {**current, **self.waiting, **changes}
        if path.is_file():
            for ending in (".previous", *([".before-repair"] if found.damage or self.whole else [])):
                with contextlib.suppress(OSError):
                    path.with_name(path.name + ending).write_bytes(path.read_bytes())
        ini.save(path, merged)
        self.waiting, self.whole = {}, False
        self._store_waiting()

    def pending(self) -> list[str]:
        """The settings that will be different after the next start."""
        if not self.whole:
            return list(self.waiting)
        now = self.found().values
        changed = [key for key in {**now, **self.waiting} if now.get(key) != self.waiting.get(key)]
        return changed or ["The settings file"]

    def apply_waiting(self) -> bool:
        if not self.waiting:
            return False
        self.write({})
        return True

    def discard_waiting(self) -> None:
        self.waiting, self.whole = {}, False
        self._store_waiting()

    def _store_waiting(self) -> None:
        if self.waiting:
            stored = {"server": str(self.layout.root), "changes": self.waiting, "whole": self.whole}
            write_json(self._waiting_file, stored, private=True)
        else:
            with contextlib.suppress(OSError):
                self._waiting_file.unlink()

    def world_overrides(self, world: Path) -> bool:
        """Worlds moved from co-op can carry their own settings, which win over this file."""
        return (world / "WorldOption.sav").is_file()
