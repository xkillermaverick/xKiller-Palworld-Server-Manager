"""Makes a zip that helps someone else find a problem, without passwords, addresses or player IDs."""

from __future__ import annotations

import json
import platform
import re
import zipfile
from datetime import datetime
from pathlib import Path

from .. import __version__
from . import catalog
from .engine import Engine

_HIDE = (
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "[address]"),
    (re.compile(r"\b(?:[0-9a-f]{1,4}:){3,7}[0-9a-f]{1,4}\b", re.IGNORECASE), "[address]"),
    (re.compile(r"\b(steam|gdk|psn|xbox|mac)_\w+", re.IGNORECASE), r"\1_[id]"),
    (re.compile(r"\b7656\d{13}\b"), "[id]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[email]"),
    (re.compile(r"https?://\S*(?:webhook|token|key)\S*", re.IGNORECASE), "[address]"),
    (re.compile(r"(?i)(password\W{1,3})\S+"), r"\1[hidden]"),
    (re.compile(r"(?i)([a-z]:\\users\\)[^\\\s\"]+"), r"\1[name]"),
)
_KEEP = ("features", "restart", "crash", "backup", "save_watch", "memory", "sleep", "server_update", "themes")


def clean(text: str) -> str:
    for pattern, replacement in _HIDE:
        text = pattern.sub(replacement, text)
    return text


def _tail(path: Path | None, size: int = 512 * 1024) -> str:
    if path is None:
        return ""
    try:
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - size))
            return stream.read(size).decode("utf-8", errors="replace")
    except OSError:
        return ""


def save(engine: Engine, target: Path) -> Path:
    from .settings import to_dict

    now = engine.snapshot
    choices = {name: value for name, value in to_dict(engine.settings).items() if name in _KEEP}
    if "backup" in choices:
        choices["backup"].pop("folder", None)
        choices["backup"].pop("copy_to", None)
    world = {}
    if engine.world is not None:
        secret = {*catalog.SECRET_KEYS, "ServerName", "ServerDescription", "PublicIP"}
        world = {key: value for key, value in engine.world.raw().items() if key not in secret}
    about = {
        "app": __version__,
        "windows": platform.platform(),
        "server_build": engine.layout.installed_build() if engine.layout else "",
        "server_version": now.info.version if now.info else "",
        "state": now.state,
        "connection": now.link,
        "made": datetime.now().isoformat(timespec="seconds"),
    }
    secrets = [engine.world.connection().password] if engine.world else []
    parts = {
        "about.json": json.dumps(about, indent=2),
        "choices.json": json.dumps(choices, indent=2),
        "world-settings.json": json.dumps(world, indent=2),
        "app.log": _tail(engine.paths.logs / "app.log"),
        "server.log": _tail(engine.process.log_file if engine.process else None),
    }
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in parts.items():
            for secret in filter(None, secrets):
                text = text.replace(secret, "[hidden]")
            archive.writestr(name, clean(text))
    return target
