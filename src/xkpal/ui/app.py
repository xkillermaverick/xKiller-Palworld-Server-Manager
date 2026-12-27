"""Opens the window, or brings forward the one that is already open."""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from .. import APP_ID, APP_NAME, __version__
from ..core import swap
from ..core.engine import Engine
from ..core.files import read_json
from ..core.logs import set_up_logging
from ..core.paths import AppPaths, asset, clean_profile
from . import theme

log = logging.getLogger(__name__)


def _catch_errors() -> None:
    """An error in one button is logged. It must not close the app that looks after the server."""

    def caught(kind, error, trace) -> None:
        log.critical("Unexpected error", exc_info=(kind, error, trace))

    sys.excepthook = caught
    threading.excepthook = lambda given: caught(given.exc_type, given.exc_value, given.exc_traceback)


def _show_other(name: str) -> bool:
    link = QLocalSocket()
    link.connectToServer(name)
    if not link.waitForConnected(1000):
        return False
    link.write(b"show")
    link.waitForBytesWritten(1000)
    return True


def _use_scale(paths: AppPaths) -> None:
    """Qt reads this once, before the first window, so it is taken from the settings file early."""
    saved = read_json(paths.settings)
    interface = saved.get("interface") if isinstance(saved, dict) else None
    scale = interface.get("scale") if isinstance(interface, dict) else None
    if isinstance(scale, int) and scale != 100 and 70 <= scale <= 200:
        os.environ["QT_SCALE_FACTOR"] = f"{scale / 100:.2f}"


def run(options: argparse.Namespace) -> int:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    if options.self_test:
        paths = AppPaths(Path(options.self_test))
    else:
        paths = AppPaths.default(clean_profile(options.profile))
    _use_scale(paths)
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(QIcon(str(asset("images", "app.ico"))))
    app.setQuitOnLastWindowClosed(False)
    try:
        paths.ensure()
    except OSError as error:
        QMessageBox.critical(None, APP_NAME, f"The app cannot write to its own folder.\n\n{paths.root}\n{error}")
        return 1

    name = "xkpal-" + hashlib.sha256(str(paths.root).lower().encode()).hexdigest()[:24]
    lock = QLockFile(str(paths.root / "app.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        if _show_other(name):
            return 0
        QMessageBox.warning(
            None, APP_NAME, "The app is already open, but it is not answering. End it first, then try again."
        )
        return 1

    set_up_logging(paths.logs)
    _catch_errors()
    log.info("%s %s", APP_NAME, __version__)
    engine = Engine(paths)
    theme.load_fonts()
    app.setStyle("Fusion")
    chosen = engine.settings.interface
    theme.apply(app, chosen.theme, chosen.accent, chosen.touch == "on")

    from .window import Window

    window = Window(engine)
    listener = QLocalServer(app)
    QLocalServer.removeServer(name)
    listener.listen(name)

    def asked() -> None:
        link = listener.nextPendingConnection()
        if link is not None:
            link.disconnected.connect(link.deleteLater)
            window.bring_forward()

    listener.newConnection.connect(asked)
    app.styleHints().colorSchemeChanged.connect(lambda _: window.follow_theme())
    app.commitDataRequest.connect(lambda _: window.save_now())
    engine.start()
    if not (options.minimized or engine.settings.interface.start_minimized) or not window.tray_ready:
        window.show()
    if options.updated:
        window.say(f"Updated to version {__version__}.", "good")
    if options.update_failed:
        window.say("The update could not be put in place, so nothing was changed.", "bad")
    if options.self_test:
        from .selftest import begin

        begin(window)
    else:
        QTimer.singleShot(4000, lambda: engine.background(lambda: swap.tidy(paths.downloads), "tidy"))
    code = app.exec()
    listener.close()
    window.finish()
    engine.close()
    lock.unlock()
    return code
