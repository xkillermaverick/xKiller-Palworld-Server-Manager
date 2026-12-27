"""The ways a server can run, in the words the pages show."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Way:
    """One way to run the server."""

    strId: str
    strTitle: str
    strHelp: str


WAYS = (
    Way("direct", "By itself", "The fastest and simplest way. This app starts the server as a normal program."),
    Way(
        "wine",
        "With Wine or Proton",
        "Runs the server for Windows on Linux or a Mac. Mods for Windows then work too.",
    ),
    Way(
        "container",
        "In a container",
        "Docker or Podman keeps the server apart from the rest of this computer. Works on Windows, Linux and Mac.",
    ),
    Way(
        "kept",
        "Another program runs it",
        "For a server that AMP, a panel, a service, LinuxGSM or your own container already starts. "
        "This app asks that program, so the two never work against each other.",
    ),
)
