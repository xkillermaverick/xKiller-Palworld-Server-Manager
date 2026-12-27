"""Several servers as one: other windows of this app here, and managers on other computers.

``code.py`` is what both sides know about each other, ``line.py`` one connection, ``neighbours.py`` the other windows,
``book.py`` what is remembered, ``turns.py`` a job for several servers, ``sharing.py`` the same bans everywhere,
``copying.py`` settings from one to others, and ``gateway.py`` opens a linked server's site in the browser.
``parts/servers.py`` holds them together.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ServersChanged:
    """Sent when something about one of the servers, or about a round, is new."""
