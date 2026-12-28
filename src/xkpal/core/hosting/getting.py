"""Installing one of these programs together with what it needs from Windows."""

from __future__ import annotations

from pathlib import Path

from .. import administrator, runtimes
from ..layout import WINDOWS
from ..tasks import Task
from . import front
from .kit import Kit
from .makers import Program


def _old_visual() -> bool:
    """Says if Windows lacks the newest Visual C++, which programs made with it want."""
    return WINDOWS and runtimes.version_here() < runtimes.newest()


def needs_somebody(objProgram: Program) -> bool:
    """Says if installing a program brings up a question, which has to wait until somebody is there."""
    if objProgram in front.SERVERS and front.needs_rights():
        return True
    return objProgram.blnVisual and not administrator.all_rights() and _old_visual()


def install(objKit: Kit, objProgram: Program, pthDownloads: Path, objTask: Task, strLine: str | None = None) -> str:
    """Gets a program, and before that what it needs from Windows. Returns its version."""
    if objProgram.blnVisual and _old_visual():
        runtimes.add(runtimes.VISUAL, None, pthDownloads, objTask)
    return objKit.install(objProgram, objTask, strLine)
