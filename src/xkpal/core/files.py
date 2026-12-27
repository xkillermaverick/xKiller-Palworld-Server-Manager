"""Small file helpers that never leave a half-written file behind."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any


def write_atomic(path: Path, data: bytes, *, private: bool = False) -> None:
    """Write to a temporary neighbour, flush it to disk, then swap it in."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if not private:
            with contextlib.suppress(OSError):
                temporary.chmod(0o644)
        replace_with_retry(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


def replace_with_retry(source: Path, target: Path, attempts: int = 6) -> None:
    """Antivirus and indexers hold files open briefly on Windows, so try again."""
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05 * 2**attempt)


def write_json(path: Path, value: Any, *, private: bool = False) -> None:
    text = json.dumps(value, indent=2, ensure_ascii=False)
    write_atomic(path, text.encode("utf-8"), private=private)


def read_json(path: Path) -> Any | None:
    """Return the parsed file, or None when it is missing or damaged."""
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def folder_size(folder: Path) -> int:
    total = 0
    stack = [folder]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total
