"""Fetches the player for videos from pypi.org, for real, and plays two small videos with it.

    python tools/real_player.py

It needs the internet, so it is not one of the usual tests. tools/try_app.py does the same with the finished program.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

VIDEOS = Path(__file__).parents[1] / "tests" / "videos"
SECONDS = 20


def plays(pthTools: Path) -> str:
    """Gets the player and tries it. Gives nothing when all is well, or else what went wrong."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication

    from xkpal.core import extras
    from xkpal.core.tasks import Task
    from xkpal.ui.scenery import media

    objApp = QGuiApplication.instance() or QGuiApplication([])
    extras.get(extras.VIDEO, pthTools, Task("Video player"))
    if not extras.use(extras.VIDEO, pthTools):
        return "Python does not find the player."
    for pthVideo in sorted(VIDEOS.iterdir()):
        objFilm = media.load(pthVideo)
        objFilm.play(True)
        dblEnd = time.monotonic() + SECONDS
        while objFilm.pixFrame.isNull() and not objFilm.strTrouble and time.monotonic() < dblEnd:
            objApp.processEvents()
            time.sleep(0.01)
        blnShown, strTrouble = not objFilm.pixFrame.isNull(), objFilm.strTrouble
        objFilm.end()
        if not blnShown:
            return f"{pthVideo.name} does not play. {strTrouble or extras.problem(extras.VIDEO)}"
        print("Played:", pthVideo.name)
    return ""


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="xkpal-player-", ignore_cleanup_errors=True) as strPlace:
        strWrong = plays(Path(strPlace))
        print(strWrong or "The video player works.")
        # Windows can not delete libraries that are in use, and Qt takes its time to close them.
        sys.stdout.flush()
        os._exit(1 if strWrong else 0)
