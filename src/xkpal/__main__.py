"""Where the app starts. Small helper jobs are handled before anything heavy is loaded."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _options(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="xKiller Palworld Server Manager")
    parser.add_argument("--version", action="store_true", help="show the version")
    parser.add_argument("--minimized", action="store_true", help="open without showing the window")
    parser.add_argument("--profile", default="", metavar="NAME", help="open the settings of another server")
    parser.add_argument("--updated", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--update-failed", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--self-test", metavar="FOLDER", help=argparse.SUPPRESS)
    return parser.parse_args(arguments)


def main() -> int:
    arguments = sys.argv[1:]
    if arguments[:1] == ["--ask-to-close"] and len(arguments) == 2:
        from .core.signals import helper

        return helper(int(arguments[1]))
    if arguments[:1] == ["--finish-update"] and len(arguments) >= 3:
        from .core.swap import finish

        return finish(Path(arguments[1]), int(arguments[2]), "".join(arguments[3:4]))
    options = _options(arguments)
    if options.version:
        from . import __version__

        print(__version__)
        return 0
    if getattr(sys, "frozen", False) and sys.platform == "win32":
        import ctypes

        # Programs this app opens must find their own files first, not the ones packed with this app.
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    from .ui.app import run

    return run(options)


if __name__ == "__main__":
    sys.exit(main())
