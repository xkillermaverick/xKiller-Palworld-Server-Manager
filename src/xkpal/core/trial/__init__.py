"""Tries a new Palworld on a copy of the server, with its world and its mods, before the real one gets it.

``double.py`` makes the copy and runs it out of the players' sight, ``flight.py`` decides what to try and what it means,
and ``verdict.py`` keeps the answer.
"""

from __future__ import annotations

from .double import TrialError, clear
from .flight import Flight, fingerprint
from .verdict import Verdict

__all__ = ["Flight", "TrialError", "Verdict", "clear", "fingerprint"]
