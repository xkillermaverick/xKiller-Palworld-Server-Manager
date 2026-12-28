"""The airlock: every picture, video, theme and website from outside stops here before anything of the app uses it.

A file is copied into a closed folder, and only what is known to be good leaves it. Nothing is ever started.

- `kinds` says what a file is by its first bytes, because anybody can give it another name.
- `pictures` keeps the parts that make a picture and leaves out the rest, such as the place where it was taken.
- `redraw` paints a picture again in a small program of its own, so whatever was hidden in the old file is gone.
- `films` goes through a video, refuses one that fetches something from elsewhere, and clears hidden details.
- `parcels` opens packed files and refuses those that unpack into far too much or into places they should not.
- `gate` puts this together. The rest of the app only calls that.
"""

from __future__ import annotations


class AirlockError(ValueError):
    """A file that was refused. The words say why, for the person who wanted to add it."""
