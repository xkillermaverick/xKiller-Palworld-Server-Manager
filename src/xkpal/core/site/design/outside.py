"""Addresses of other websites that can be shown inside a page: films, and frames."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

# Each player: where it comes from, and what stands before the ID of the film. YouTube has one that sets no cookies.
PLAYERS = {
    "youtube": ("https://www.youtube-nocookie.com", "/embed/"),
    "vimeo": ("https://player.vimeo.com", "/video/"),
}


def origin(strAddress: str) -> str:
    """The website an address belongs to, such as https://example.com. Only encrypted ones count."""
    try:
        objParts = urlsplit(strAddress)
        strHost, intPort = objParts.hostname or "", objParts.port
    except ValueError:
        return ""
    # Whatever stands here ends up in the rules for the browser, so nothing but a plain name is let through.
    if objParts.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", strHost):
        return ""
    return f"https://{strHost}" + (f":{intPort}" if intPort else "")


def film(strAddress: str) -> tuple[str, str] | None:
    """The player and the ID behind a link to YouTube or Vimeo."""
    strHost = origin(strAddress).removeprefix("https://").removeprefix("www.").removeprefix("m.")
    objParts = urlsplit(strAddress)
    lstPath = [strOne for strOne in objParts.path.split("/") if strOne]
    if strHost == "youtu.be" and lstPath:
        strId = lstPath[0]
    elif strHost in ("youtube.com", "youtube-nocookie.com"):
        blnNamed = len(lstPath) > 1 and lstPath[0] in ("embed", "shorts", "live")
        strId = lstPath[1] if blnNamed else parse_qs(objParts.query).get("v", [""])[0]
    elif strHost in ("vimeo.com", "player.vimeo.com") and lstPath:
        return ("vimeo", lstPath[-1]) if lstPath[-1].isdecimal() and len(lstPath[-1]) < 16 else None
    else:
        return None
    return ("youtube", strId) if re.fullmatch(r"[\w-]{6,20}", strId, re.ASCII) else None


def player(strAddress: str) -> str:
    """The address of the player for a film. Empty when it is not a film."""
    if (tupFilm := film(strAddress)) is None:
        return ""
    strPlace, strPath = PLAYERS[tupFilm[0]]
    return f"{strPlace}{strPath}{tupFilm[1]}"
