"""Mods from start to end: finding them on websites, putting them in the right folder, and taking them out again.

`goods.py` says what a mod on a website is. `nexus.py` and `thunder.py` each know one website. `judge.py` tells
from a mod's page whether it is meant for a server. `archive.py` unpacks a file, `placing.py` knows which folder
each kind of mod belongs in, and `keeper.py` puts it there and remembers it, so it can be undone.
"""


class ArrivalChanged:
    """Something happened with a mod that somebody is downloading, or a new version was found. Pages listen to this."""
