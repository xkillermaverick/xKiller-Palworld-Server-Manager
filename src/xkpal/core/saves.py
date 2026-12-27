"""Lists the worlds in a server folder and picks which one the server loads."""

from __future__ import annotations

import re
import secrets
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import ini
from .files import folder_size, replace_with_retry
from .layout import ServerLayout
from .tasks import Task

USER_SECTION = "/Script/Pal.PalGameLocalSettings"
_WORLD_ID = re.compile(r"[0-9A-Fa-f]{32}")


@dataclass(frozen=True, slots=True)
class World:
    id: str
    folder: Path
    active: bool
    size: int
    players: int
    saved_at: float


def active_world(layout: ServerLayout) -> str:
    return ini.read_simple(layout.user_settings, "DedicatedServerName") or ""


def valid_id(text: str) -> bool:
    return bool(_WORLD_ID.fullmatch(text))


def new_id() -> str:
    return secrets.token_hex(16).upper()


def list_worlds(layout: ServerLayout) -> list[World]:
    current = active_world(layout).lower()
    worlds = []
    try:
        folders = [folder for folder in layout.worlds.iterdir() if folder.is_dir()]
    except OSError:
        return []
    for folder in folders:
        level = folder / "Level.sav"
        try:
            saved_at = level.stat().st_mtime
        except OSError:
            continue
        players = sum(1 for item in (folder / "Players").glob("*.sav") if not item.stem.endswith("_dps"))
        worlds.append(World(folder.name, folder, folder.name.lower() == current, folder_size(folder), players, saved_at))
    return sorted(worlds, key=lambda world: (not world.active, -world.saved_at))


def import_world(layout: ServerLayout, source: Path, task: Task) -> str:
    """Copy a world folder in and return its ID. The original is never changed."""
    if (source / "Level.sav").is_file():
        pass
    elif len(found := [item.parent for item in source.glob("*/Level.sav")]) == 1:
        source = found[0]
    else:
        raise ValueError("Choose the folder that has Level.sav in it.")
    if source.resolve().is_relative_to(layout.worlds.resolve()):
        raise ValueError("That world is already on this server.")
    world_id = source.name.upper() if valid_id(source.name) else new_id()
    if (layout.worlds / world_id).exists():
        world_id = new_id()
    size = folder_size(source)
    layout.worlds.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(layout.worlds).free < size + 256 * 1024**2:
        raise ValueError("There is not enough free space for this world.")
    staging = layout.worlds / f".adding-{world_id}"
    shutil.rmtree(staging, ignore_errors=True)
    try:
        task.update("Copying the world")
        shutil.copytree(source, staging, ignore=lambda folder, names: ["backup"] if Path(folder) == source else [])
        replace_with_retry(staging, layout.worlds / world_id)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return world_id


def set_options_aside(world: Path) -> None:
    """A co-op world can carry its own settings, which win over the server's. Renamed, not deleted."""
    source = world / "WorldOption.sav"
    replace_with_retry(source, source.with_name("WorldOption.sav.aside"))


def set_active_world(layout: ServerLayout, world_id: str) -> None:
    """The server must be stopped, because it writes this file again when it closes."""
    if not valid_id(world_id):
        raise ValueError("A world ID is 32 letters and numbers.")
    ini.write_simple(layout.user_settings, USER_SECTION, "DedicatedServerName", world_id)
