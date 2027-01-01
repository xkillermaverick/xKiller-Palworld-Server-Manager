"""Where the app starts. Small helper jobs are handled before anything heavy is loaded."""

from __future__ import annotations

import argparse
import sys


def _options(lstArguments: list[str]) -> argparse.Namespace:
    """Reads the words the app was started with."""
    objParser = argparse.ArgumentParser(prog="xKiller Outpost")
    objParser.add_argument("--version", action="store_true", help="show the version")
    objParser.add_argument("--minimized", action="store_true", help="open without showing the window")
    objParser.add_argument("--profile", default="", metavar="NAME", help="open the settings of another server")
    objParser.add_argument(
        *("--no-window", "--headless"), action="store_true", help="look after the server without a window, until Ctrl+C"
    )
    objParser.add_argument(
        "--control-panel", action="store_true", help="with --no-window: open the control panel and show how to sign in"
    )
    objParser.add_argument(
        "--at-boot",
        choices=("on", "off", "show", "forget"),
        metavar="{on,off,show}",
        help="look after the server from the moment the computer starts, also when nobody is signed in",
    )
    objParser.add_argument("--setup", metavar="FILE", help="set up this computer with a setup file from another one")
    objParser.add_argument("--service", action="store_true", help=argparse.SUPPRESS)
    objParser.add_argument("--service-setup", metavar="PLAN", help=argparse.SUPPRESS)
    objParser.add_argument("--asked", action="store_true", help=argparse.SUPPRESS)
    objParser.add_argument("--updated", action="store_true", help=argparse.SUPPRESS)
    objParser.add_argument("--update-failed", action="store_true", help=argparse.SUPPRESS)
    objParser.add_argument("--app-changed", action="store_true", help=argparse.SUPPRESS)
    objParser.add_argument("--python-failed", action="store_true", help=argparse.SUPPRESS)
    objParser.add_argument("--self-test", metavar="FOLDER", help=argparse.SUPPRESS)
    return objParser.parse_args(lstArguments)


def main() -> int:
    """Starts the app, or does one of the small jobs that a second copy of it is started for."""
    lstArguments = sys.argv[1:]
    if lstArguments[:1] == ["--ask-to-close"] and len(lstArguments) in (2, 3):
        from .core.signals import helper

        return helper(int(lstArguments[1]), len(lstArguments) == 2)
    if lstArguments[:1] == ["--redraw"] and len(lstArguments) == 3:
        from .core.airlock.redraw import work

        return work(*lstArguments[1:])
    objOptions = _options(lstArguments)
    if objOptions.version:
        from . import __version__

        print(__version__)
        return 0
    if objOptions.service_setup:
        from .core.service.onwindows import set_up

        return set_up(objOptions.service_setup)
    if objOptions.setup and not _set_up(objOptions):
        return 1
    if objOptions.no_window or objOptions.service or objOptions.at_boot:
        return _without_window(objOptions)
    if objOptions.setup:
        return 0
    from .ui.app import run

    return run(objOptions)


def _set_up(objOptions: argparse.Namespace) -> bool:
    """Uses a setup file. Says if the app can go on, and why not in the terminal."""
    from pathlib import Path

    from .core.paths import AppPaths, clean_profile
    from .core.service import setupfile

    try:
        return setupfile.use(Path(objOptions.setup), AppPaths.default(clean_profile(objOptions.profile)))
    except setupfile.SetupError as excError:
        print(excError)
        return False


def _without_window(objOptions: argparse.Namespace) -> int:
    """Everything that works in a terminal, on a computer without a screen too."""
    import os

    from .core import agreement
    from .core.paths import AppPaths, clean_profile
    from .core.service import firststart

    strProfile = clean_profile(objOptions.profile)
    if objOptions.no_window:
        dicWords = {**os.environ, **({"XKPAL_PANEL": "on"} if objOptions.control_panel else {})}
        for strWrong in firststart.take(AppPaths.default(strProfile).ensure(), dicWords):
            print(strWrong)
    blnAsk = not objOptions.service and objOptions.at_boot != "forget"
    if blnAsk and not agreement.ask_in_terminal(AppPaths.default(strProfile)):
        print("Nothing was started.")
        return 1
    if objOptions.at_boot:
        from .core.service.terminal import forget, from_terminal

        if objOptions.at_boot == "forget":
            return forget()
        return from_terminal(AppPaths.default(strProfile), objOptions.at_boot)
    from .core.service.runner import run

    return run(strProfile, blnService=objOptions.service)


if __name__ == "__main__":
    sys.exit(main())
