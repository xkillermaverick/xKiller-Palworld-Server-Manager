"""The sky for what the server is doing, as a weather app shows the weather.

Running follows the time of day. Stopped is a quiet night, starting is dawn, stopping is dusk, and a server that does not
answer is under gray cloud with rain. The words beside it say the same.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from ...core.colors import mixed
from ...core.engine import State


@dataclass(frozen=True, slots=True)
class Mood:
    """Colors from the top of the sky down to the horizon, and what is in it."""

    tupSky: tuple[str, str, str]
    strFar: str
    strNear: str
    strGlow: str = ""
    dblStars: float = 0.0
    blnMoon: bool = False
    dblSun: float = 0.0
    strClouds: str = ""
    blnLights: bool = False
    # How much white is in everything on the ground.
    dblMist: float = 0.0
    # Lies behind a dark window, not on its own.
    blnBehind: bool = False


MOODS = {
    "day": Mood(
        ("#0A4FA8", "#2378CF", "#7DBBEC"), "#2F6FA6", "#17496B", "#FFF3C4", dblSun=0.74, strClouds="#FFFFFF", blnLights=True
    ),
    "morning": Mood(
        ("#1D4C94", "#5F7FBE", "#F6C08E"), "#6C6A97", "#2C3A63", "#FFD9A0", dblSun=0.2, strClouds="#FFE7D2", blnLights=True
    ),
    "evening": Mood(
        ("#2A2A6E", "#9A4778", "#F79A5B"), "#6B3B6C", "#2B2147", "#FFC27A", dblSun=0.14, strClouds="#FFC9A3", blnLights=True
    ),
    "night": Mood(
        ("#0B1744", "#1E3677", "#4F6BB0"), "#24407E", "#101E49", "#9DB7FF", dblStars=0.8, blnMoon=True, blnLights=True
    ),
    "asleep": Mood(("#0D0F1C", "#1B1F36", "#33395A"), "#222742", "#10121F", dblStars=1.0, blnMoon=True),
    "dawn": Mood(("#1F2458", "#6C4482", "#F29A76"), "#4E3A6E", "#211F42", "#FFB98A", dblStars=0.35, dblSun=0.02),
    "dusk": Mood(("#17153C", "#4B2A5E", "#B9566A"), "#38264F", "#17132C", "#E58A7A", dblStars=0.5, dblSun=-0.12),
    "storm": Mood(("#22272E", "#3A424C", "#5C6672"), "#39424C", "#1C2127", strClouds="#8A949F"),
}


def _deep(objMood: Mood) -> Mood:
    """The same sky for behind a dark window: its bright colors deeper, so white words need hardly any veil over it."""
    # Stars would look like dust behind the words on a card.
    objMood = replace(objMood, dblStars=objMood.dblStars * 0.5, blnBehind=True)
    if objMood.dblSun <= 0:
        return objMood
    tupLess = (0.42, 0.5, 0.56)
    return replace(
        objMood,
        tupSky=tuple(mixed(strOne, "#050A1C", dblLess) for strOne, dblLess in zip(objMood.tupSky, tupLess, strict=True)),
        strFar=mixed(objMood.strFar, "#050A1C", 0.42),
        strNear=mixed(objMood.strNear, "#050A1C", 0.36),
        strGlow=mixed(objMood.strGlow, "#7A5A3A", 0.45) if objMood.strGlow else "",
        strClouds=mixed(objMood.strClouds, "#3C5C8C", 0.7) if objMood.strClouds else "",
    )


def _bright(objMood: Mood) -> Mood:
    """The same sky for behind a light window, as if painted with much water, so dark words need hardly any veil over it."""
    tupMore = (0.6, 0.66, 0.7) if objMood.dblSun > 0 else (0.7, 0.7, 0.7)
    return replace(
        objMood,
        tupSky=tuple(mixed(strOne, "#FFFFFF", dblMore) for strOne, dblMore in zip(objMood.tupSky, tupMore, strict=True)),
        strGlow="#FFFFFF" if objMood.strGlow else "",
        dblStars=0.0,
        strClouds="#FFFFFF" if objMood.strClouds else "",
        dblMist=0.6,
    )


# Behind a light window, and behind a dark one. The names are the same.
BRIGHT = {strName: _bright(objMood) for strName, objMood in MOODS.items()}
DEEP = {strName: _deep(objMood) for strName, objMood in MOODS.items()}


def mood(enmState: State, blnAsleep: bool = False, dblHour: float | None = None) -> str:
    """Picks the sky that fits what the server is doing and the time of day."""
    if blnAsleep or enmState in (State.STOPPED, State.NO_SERVER):
        return "asleep"
    if enmState in (State.STARTING, State.INSTALLING):
        return "dawn"
    if enmState is State.STOPPING:
        return "dusk"
    if enmState is State.AWAY:
        return "storm"
    if dblHour is None:
        dtmNow = datetime.now()
        dblHour = dtmNow.hour + dtmNow.minute / 60
    if 5 <= dblHour < 9:
        return "morning"
    if 9 <= dblHour < 17:
        return "day"
    return "evening" if 17 <= dblHour < 20.5 else "night"
