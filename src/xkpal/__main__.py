"""Where the app starts. Small helper jobs are handled before anything heavy is loaded."""

from __future__ import annotations

import argparse
import sys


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
    objOptions = _options(lstArguments)
    if objOptions.version:
        from . import __version__

        print(__version__)
        return 0
    from .ui.app import run

    return run(objOptions)


if __name__ == "__main__":
    sys.exit(main())
