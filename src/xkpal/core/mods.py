"""Finds server mods and switches official Workshop mods on and off."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import addons, ini
from .files import write_atomic
from .layout import ServerLayout

SECTION = "[PalModSettings]"
_BASE_PAKS = ("pal-windows", "pal-linux", "pal-windowsserver", "pal-linuxserver", "global")


@dataclass(frozen=True, slots=True)
class Mod:
    name: str
    kind: str
    location: Path
    enabled: bool = True
    package: str = ""
    version: str = ""
    author: str = ""
    server_ready: bool = True

    @property
    def can_switch(self) -> bool:
        return bool(self.package)


def settings_file(layout: ServerLayout) -> Path:
    return layout.mods / "PalModSettings.ini"


def _read_settings(layout: ServerLayout) -> tuple[list[str], bool, list[str], str]:
    try:
        text, _ = ini.read_text(settings_file(layout))
    except OSError:
        return [], False, [], ""
    lines = text.splitlines()
    master = False
    active: list[str] = []
    workshop = ""
    for line in lines:
        name, separator, value = line.partition("=")
        if not separator or line.lstrip().startswith(("#", ";")):
            continue
        name, value = name.strip().lower(), value.strip()
        if name == "bglobalenablemod":
            master = value.lower() == "true"
        elif name == "activemodlist" and value:
            active.append(value)
        elif name == "workshoprootdir":
            workshop = value
    return lines, master, active, workshop


def mods_allowed(layout: ServerLayout) -> bool:
    return _read_settings(layout)[1]


def _workshop(layout: ServerLayout) -> list[Mod]:
    _, _, active, custom = _read_settings(layout)
    folders = [layout.mods / "Workshop"]
    if custom:
        folders.append(Path(custom))
    found: dict[str, Mod] = {}
    for folder in folders:
        for info in sorted(folder.glob("*/Info.json")):
            try:
                raw = json.loads(info.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            if not isinstance(raw, dict) or not (package := str(raw.get("PackageName") or "")):
                continue
            rules = raw.get("InstallRule") or raw.get("InstallRules") or []
            ready = any(isinstance(rule, dict) and rule.get("IsServer") is True for rule in rules)
            found.setdefault(
                package,
                Mod(
                    name=str(raw.get("ModName") or package),
                    kind="Workshop mod",
                    location=info.parent,
                    enabled=package in active,
                    package=package,
                    version=str(raw.get("Version") or ""),
                    author=str(raw.get("Author") or ""),
                    server_ready=ready,
                ),
            )
    return list(found.values())


def _loaders(layout: ServerLayout) -> list[Mod]:
    found = []
    for script in (
        layout.binaries / "ue4ss" / "UE4SS.dll",
        layout.binaries / "UE4SS.dll",
        layout.mods / "NativeMods" / "UE4SS" / "UE4SS.dll",
    ):
        if script.is_file():
            found.append(Mod("UE4SS", "Mod loader", script.parent))
            found += _lua(script.parent / "Mods")
            break
    guard = layout.binaries / "PalDefender.dll"
    if guard.is_file():
        found.append(Mod("PalDefender", "Anti-cheat", guard))
    old_guard = layout.binaries / "PalGuard.dll"
    if old_guard.is_file():
        found.append(Mod("PalGuard (replaced by PalDefender)", "Anti-cheat", old_guard))
    return found


def _lua(folder: Path) -> list[Mod]:
    switched: dict[str, bool] = {}
    try:
        for line in (folder / "mods.txt").read_text(encoding="utf-8-sig").splitlines():
            name, separator, value = line.partition(":")
            if separator and not name.lstrip().startswith(";"):
                switched[name.strip().lower()] = value.strip() == "1"
    except OSError:
        pass
    found = []
    try:
        entries = sorted(entry for entry in folder.iterdir() if entry.is_dir())
    except OSError:
        return []
    for entry in entries:
        if entry.name.lower() == "shared" or not ((entry / "Scripts").is_dir() or (entry / "dlls").is_dir()):
            continue
        enabled = (entry / "enabled.txt").is_file() or switched.get(entry.name.lower(), False)
        found.append(Mod(entry.name, "UE4SS mod", entry, enabled))
    return found


def _paks(layout: ServerLayout) -> list[Mod]:
    found = []
    for pak in sorted(layout.paks.rglob("*.pak")):
        if pak.parent == layout.paks and pak.stem.lower().startswith(_BASE_PAKS):
            continue
        if "~WorkshopMods" in pak.parts:
            continue
        kind = "Logic mod" if "LogicMods" in pak.parts else "Content mod"
        found.append(Mod(pak.stem, kind, pak))
    return found


def list_mods(layout: ServerLayout) -> list[Mod]:
    return [*_loaders(layout), *_workshop(layout), *_paks(layout)]


def set_enabled(layout: ServerLayout, package: str, enabled: bool) -> None:
    lines, _, active, _ = _read_settings(layout)
    wanted = [name for name in active if name != package]
    if enabled:
        wanted.append(package)
    _write(layout, lines, wanted, None)


def set_mods_allowed(layout: ServerLayout, allowed: bool) -> None:
    lines, _, active, _ = _read_settings(layout)
    _write(layout, lines, active, allowed)


def _write(layout: ServerLayout, lines: list[str], active: list[str], allowed: bool | None) -> None:
    def named(line: str, name: str) -> bool:
        return line.partition("=")[0].strip().lower() == name

    if allowed is None:
        allowed = any(named(line, "bglobalenablemod") and "true" in line.lower() for line in lines)
        allowed = allowed or bool(active)
    kept = [line for line in lines if not named(line, "activemodlist") and not named(line, "bglobalenablemod")]
    try:
        index = next(i for i, line in enumerate(kept) if line.strip().lower() == SECTION.lower())
    except StopIteration:
        kept.append(SECTION)
        index = len(kept) - 1
    kept[index + 1 : index + 1] = [
        f"bGlobalEnableMod={'true' if allowed else 'false'}",
        *(f"ActiveModList={name}" for name in active),
    ]
    write_atomic(settings_file(layout), ("\r\n".join(kept) + "\r\n").encode("utf-8"))


def lua_folder(layout: ServerLayout) -> Path | None:
    """Where script mods go, or nothing when UE4SS is missing."""
    for mod in _loaders(layout):
        if mod.name == "UE4SS":
            return mod.location / "Mods"
    return None


def add_file(layout: ServerLayout, source: Path) -> list[str]:
    """Put a mod from a zip or a .pak where the server looks for it. Returns what was added."""
    if source.suffix.lower() == ".pak":
        target = layout.paks / "~mods" / source.name
        _new(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        return [source.stem]
    with tempfile.TemporaryDirectory(prefix="xkpal-") as temporary:
        root = Path(temporary)
        addons.unpack(source, root)
        moves = [*_workshop_moves(layout, root), *_lua_moves(layout, root)]
        moves += _pak_moves(layout, root, [folder for folder, _ in moves])
        if not moves:
            raise ValueError("No Palworld mod was found in that file.")
        for _, target in moves:
            _new(target)
        for origin, target in moves:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(origin, target)
            if (target / "Scripts").is_dir() and not (target / "Info.json").exists():
                (target / "enabled.txt").touch()
        return [
            target.stem if target.suffix else target.name for _, target in moves if target.suffix not in (".ucas", ".utoc")
        ]


def _new(target: Path) -> None:
    if target.exists():
        raise ValueError(f"{target.stem} is already installed. Remove the old copy first.")


def _workshop_moves(layout: ServerLayout, root: Path) -> list[tuple[Path, Path]]:
    moves = []
    for info in list(root.rglob("Info.json")):
        try:
            package = str(json.loads(info.read_text(encoding="utf-8-sig")).get("PackageName") or "")
        except (OSError, ValueError, AttributeError):
            continue
        if re.fullmatch(r"[\w.\- ]{1,100}", package) and package.strip(". "):
            folder = info.parent
            if folder == root:
                folder = root / "~package"
                items = list(root.iterdir())
                folder.mkdir()
                for item in items:
                    shutil.move(item, folder / item.name)
            moves.append((folder, layout.mods / "Workshop" / package))
    return moves


def _lua_moves(layout: ServerLayout, root: Path) -> list[tuple[Path, Path]]:
    moves = []
    for script in root.rglob("main.lua"):
        folder = script.parent.parent
        if (
            script.parent.name.lower() != "scripts"
            or folder == root
            or any((up / "Info.json").exists() for up in script.parents)
        ):
            continue
        target = lua_folder(layout)
        if target is None:
            raise ValueError("This is a script mod, which needs UE4SS. Install UE4SS first.")
        moves.append((folder, target / folder.name))
    return moves


def _pak_moves(layout: ServerLayout, root: Path, taken: list[Path]) -> list[tuple[Path, Path]]:
    moves = []
    for item in root.rglob("*"):
        if item.suffix.lower() not in (".pak", ".ucas", ".utoc") or any(folder in item.parents for folder in taken):
            continue
        logic = any(part.lower() == "logicmods" for part in item.relative_to(root).parts)
        moves.append((item, layout.paks / ("LogicMods" if logic else "~mods") / item.name))
    return moves


def remove(layout: ServerLayout, mod: Mod) -> None:
    """Only mods this page can recognize, and never the loader or the game's own files."""
    if mod.kind in ("Mod loader", "Anti-cheat"):
        raise ValueError("Remove this one from the add-ons list.")
    if mod.package:
        set_enabled(layout, mod.package, False)
    if mod.location.is_dir():
        shutil.rmtree(mod.location)
        return
    for ending in (".pak", ".ucas", ".utoc"):
        mod.location.with_suffix(ending).unlink(missing_ok=True)
