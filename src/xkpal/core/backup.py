"""World backups: checked after writing, thinned with care, restored reversibly."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

from . import saves
from .files import replace_with_retry
from .layout import ServerLayout
from .settings import BackupSettings
from .tasks import Task

log = logging.getLogger(__name__)

MANIFEST = "backup.json"
_NAME = re.compile(r"palworld-(\d{8}-\d{6})(?:-(\d+))?-(auto|manual|restart|update|restore|edit|import)\.zip")
REASONS = {
    "auto": "Scheduled",
    "manual": "Made by you",
    "restart": "Before a restart",
    "update": "Before an update",
    "restore": "Before a restore",
    "edit": "Before editing",
    "import": "Before adding a world",
}
MAX_RESTORE = 200 * 1024**3


class BackupError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Backup:
    path: Path
    made_at: float
    reason: str
    size: int

    @property
    def label(self) -> str:
        return REASONS.get(self.reason, "Backup")


def list_backups(folder: Path) -> list[Backup]:
    """Newest first. Files this app did not make are ignored."""
    found = []
    try:
        entries = list(folder.iterdir())
    except OSError:
        return []
    for entry in entries:
        match = _NAME.fullmatch(entry.name)
        if not match:
            continue
        with contextlib.suppress(OSError, ValueError):
            made = datetime.strptime(match[1], "%Y%m%d-%H%M%S").timestamp()
            found.append(Backup(entry, made + int(match[2] or 0) / 1000, match[3], entry.stat().st_size))
    return sorted(found, key=lambda backup: backup.made_at, reverse=True)


def _files(world: Path) -> list[Path]:
    """Everything in the world except the game's own nested backups."""
    result = []
    for folder, names, files in os.walk(world):
        if Path(folder) == world:
            names[:] = [name for name in names if name.lower() != "backup"]
        result += [Path(folder) / name for name in files]
    return sorted(result)


def _add(archive: zipfile.ZipFile, source: Path, name: str) -> None:
    """Copy one file, reading again if the server changed it part-way through."""
    for attempt in range(5):
        before = source.stat()
        data = source.read_bytes()
        after = source.stat()
        if (before.st_mtime_ns, before.st_size) == (after.st_mtime_ns, after.st_size) and len(data) == after.st_size:
            info = zipfile.ZipInfo.from_file(source, name, strict_timestamps=False)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data, compresslevel=3)
            return
        time.sleep(0.4 * (attempt + 1))
    raise BackupError(f"{source.name} keeps changing. Try the backup again in a moment.")


def create(layout: ServerLayout, folder: Path, reason: str, task: Task) -> Backup:
    world_id = saves.active_world(layout)
    world = layout.worlds / world_id if world_id else None
    if world is None or not (world / "Level.sav").is_file():
        candidates = saves.list_worlds(layout)
        if len(candidates) != 1:
            raise BackupError("There is no world to back up yet. Start the server once first.")
        world, world_id = candidates[0].folder, candidates[0].id
    level = world / "Level.sav"
    if level.stat().st_size == 0:
        raise BackupError("The world file is empty, so no backup was made. Your older backups are untouched.")

    folder.mkdir(parents=True, exist_ok=True)
    files = _files(world)
    total = sum(item.stat().st_size for item in files if item.exists())
    if shutil.disk_usage(folder).free < total + 256 * 1024**2:
        raise BackupError(f"There is not enough free space in {folder} for a backup.")

    stamp = datetime.now()
    name = f"palworld-{stamp:%Y%m%d-%H%M%S}-{reason}.zip"
    serial = 0
    while (folder / name).exists():
        serial += 1
        name = f"palworld-{stamp:%Y%m%d-%H%M%S}-{serial}-{reason}.zip"
    target = folder / name
    partial = target.with_suffix(".partial")
    try:
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
            for index, item in enumerate(files):
                task.check()
                task.update(f"Backing up {item.name}", index * 90 / max(1, len(files)))
                try:
                    _add(archive, item, f"world/{item.relative_to(world).as_posix()}")
                except FileNotFoundError:
                    # Players' files can come and go while the server runs. The world file cannot.
                    if item == level:
                        raise
            for extra in (layout.world_settings, layout.user_settings):
                if extra.is_file():
                    _add(archive, extra, f"config/{extra.name}")
            details = {"format": 1, "world": world_id, "made": stamp.isoformat(timespec="seconds"), "reason": reason}
            archive.writestr(MANIFEST, json.dumps(details, indent=2))
        task.update("Checking the backup", 95)
        check(partial)
        replace_with_retry(partial, target)
    except (OSError, zipfile.BadZipFile) as error:
        raise BackupError(f"The backup could not be written: {error}") from error
    finally:
        with contextlib.suppress(OSError):
            partial.unlink()
    return Backup(target, stamp.timestamp(), reason, target.stat().st_size)


def check(path: Path) -> str:
    """Read the whole archive back. Returns the world ID, or raises when it is not usable."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            if "world/Level.sav" not in names or archive.getinfo("world/Level.sav").file_size == 0:
                raise BackupError("This backup has no world in it.")
            if damaged := archive.testzip():
                raise BackupError(f"This backup is damaged ({damaged}).")
            details = json.loads(archive.read(MANIFEST)) if MANIFEST in names else {}
    except (OSError, zipfile.BadZipFile, ValueError) as error:
        raise BackupError("This backup cannot be opened.") from error
    return str(details.get("world", ""))


def thin(folder: Path, keep_count: int, keep_days: int) -> list[Path]:
    """Delete old backups by count and age. The newest one always stays."""
    backups = list_backups(folder)
    oldest = time.time() - keep_days * 86400 if keep_days else 0.0
    removed = []
    for index, backup in enumerate(backups):
        if index == 0 or (index < keep_count and backup.made_at >= oldest):
            continue
        try:
            backup.path.unlink()
            removed.append(backup.path)
        except OSError:
            log.warning("Could not delete the old backup %s", backup.path, exc_info=True)
    return removed


def spread(folder: Path) -> list[Path]:
    """Keep two days of everything, then one a day for a month, then one a month. Yours always stay."""
    now = time.time()
    kept: set[str] = set()
    removed = []
    for index, backup in enumerate(list_backups(folder)):
        age = now - backup.made_at
        if index == 0 or backup.reason == "manual" or age < 2 * 86400:
            continue
        slot = datetime.fromtimestamp(backup.made_at).strftime("%Y-%m-%d" if age < 31 * 86400 else "%Y-%m")
        if slot not in kept:
            kept.add(slot)
            continue
        try:
            backup.path.unlink()
            removed.append(backup.path)
        except OSError:
            log.warning("Could not delete the old backup %s", backup.path, exc_info=True)
    return removed


def tidy(folder: Path, options: BackupSettings) -> None:
    if options.keep == "spread":
        spread(folder)
    else:
        thin(folder, options.keep_count, options.keep_days)


def copy_elsewhere(backup: Backup, folder: Path) -> None:
    """A second copy, for example on another drive or in a synced folder."""
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f"{backup.path.name}.partial"
    try:
        shutil.copyfile(backup.path, partial)
        check(partial)
        replace_with_retry(partial, folder / backup.path.name)
    finally:
        with contextlib.suppress(OSError):
            partial.unlink()


def _safe_name(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or ":" in name or "\\" in name:
        raise BackupError("This backup contains an unsafe path and was not used.")
    return path


def restore(layout: ServerLayout, backup: Path, task: Task) -> str:
    """Swap the backed-up world in. The caller has stopped the server and made a safety copy."""
    task.update("Checking the backup", 5)
    world_id = check(backup) or saves.active_world(layout)
    if not saves.valid_id(world_id):
        raise BackupError("This backup does not say which world it belongs to.")
    target = layout.worlds / world_id
    staging = layout.worlds / f".restoring-{world_id}"
    aside = layout.worlds / f".replaced-{world_id}"
    layout.worlds.mkdir(parents=True, exist_ok=True)
    _recover(target, aside)
    shutil.rmtree(staging, ignore_errors=True)
    try:
        with zipfile.ZipFile(backup) as archive:
            members = [item for item in archive.infolist() if item.filename.startswith("world/") and not item.is_dir()]
            needed = sum(item.file_size for item in members)
            if needed > MAX_RESTORE or shutil.disk_usage(layout.worlds).free < needed + 256 * 1024**2:
                raise BackupError("There is not enough free space to restore this backup.")
            for index, item in enumerate(members):
                task.check()
                task.update("Copying the world back", 10 + index * 80 / len(members))
                relative = _safe_name(item.filename).relative_to("world")
                destination = staging.joinpath(*relative.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as source, destination.open("wb") as output:
                    shutil.copyfileobj(source, output, 1024 * 1024)
        task.update("Switching worlds", 95, can_cancel=False)
        if target.exists():
            replace_with_retry(target, aside)
        try:
            replace_with_retry(staging, target)
        except OSError:
            _recover(target, aside)
            raise
        saves.set_active_world(layout, world_id)
        # The game's own rolling backups live inside the world folder, so carry them over.
        if (aside / "backup").is_dir() and not (target / "backup").exists():
            with contextlib.suppress(OSError):
                replace_with_retry(aside / "backup", target / "backup")
        shutil.rmtree(aside, ignore_errors=True)
    except OSError as error:
        raise BackupError(f"The world could not be restored: {error}") from error
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return world_id


def _recover(target: Path, aside: Path) -> None:
    """Put the original world back if an earlier swap was interrupted."""
    if not aside.exists():
        return
    if target.exists():
        shutil.rmtree(aside, ignore_errors=True)
    else:
        replace_with_retry(aside, target)
