"""Where the app starts. Small helper jobs are handled before anything heavy is loaded."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _options(lstArguments: list[str]) -> argparse.Namespace:
    """Reads the words the app was started with."""
    objParser = argparse.ArgumentParser(prog="xKiller Palworld Server Manager")
    objParser.add_argument("--version", action="store_true", help="show the version")
    objParser.add_argument("--minimized", action="store_true", help="open without showing the window")
    objParser.add_argument("--profile", default="", metavar="NAME", help="open the settings of another server")
    objParser.add_argument("--updated", action="store_true", help=argparse.SUPPRESS)
    objParser.add_argument("--update-failed", action="store_true", help=argparse.SUPPRESS)
    objParser.add_argument("--self-test", metavar="FOLDER", help=argparse.SUPPRESS)
    return objParser.parse_args(lstArguments)


def main() -> int:
    """Starts the app, or does one of the small jobs that a second copy of it is started for."""
    lstArguments = sys.argv[1:]
    if lstArguments[:1] == ["--ask-to-close"] and len(lstArguments) == 2:
        from .core.signals import helper

        return helper(int(lstArguments[1]))
    if lstArguments[:1] == ["--finish-update"] and len(lstArguments) >= 3:
        from .core.swap import finish

        return finish(Path(lstArguments[1]), int(lstArguments[2]), "".join(lstArguments[3:4]))
    objOptions = _options(lstArguments)
    if objOptions.version:
        from . import __version__

        print(__version__)
        return 0
    if getattr(sys, "frozen", False) and sys.platform == "win32":
        import ctypes

        # Programs this app opens must find their own files first, not the ones packed with this app.
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    from .ui.app import run

    return run(objOptions)


if __name__ == "__main__":
    sys.exit(main())
