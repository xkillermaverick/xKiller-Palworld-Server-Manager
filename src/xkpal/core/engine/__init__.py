"""Runs the server and everything around it. Knows nothing about the window.

The engine is one object, written in several files so that each can be read by itself. They build on each other:

    states      the words for what the server does, and the picture of it that is made every few seconds
    base        settings, records, and the way to the server
    jobs        one job at a time, and telling what happens
    distant     ending and starting a server that runs somewhere else
    steps       ending and starting a server, and a backup in between, for all jobs that need it

And on top of these, what can be done with a server:

    watching    looks at it every few seconds
    running     start, stop and restart
    installing  install, update, and go back to an older version
    worldjobs   backups, worlds and the settings of the game
    modjobs     mods and community tools
    guardjobs   PalDefender and the guest list
    controls    messages, kicks, bans and commands

A name that starts with a line, like _begin, is for these files only. The rest of the app uses the other ones.
"""

from __future__ import annotations

from .controls import Controls
from .guardjobs import GuardJobs
from .installing import Installing
from .modjobs import ModJobs
from .running import Running
from .states import PROBLEMS, Busy, Ended, Held, Link, LogLine, SettingsChanged, Snapshot, State, TaskView
from .watching import Watching
from .worldjobs import WorldJobs

__all__ = [
    "PROBLEMS",
    "Busy",
    "Ended",
    "Engine",
    "Held",
    "Link",
    "LogLine",
    "SettingsChanged",
    "Snapshot",
    "State",
    "TaskView",
]


class Engine(Watching, Running, Installing, WorldJobs, ModJobs, GuardJobs, Controls):
    """The heart of the app: looks after one server and runs one job at a time."""
