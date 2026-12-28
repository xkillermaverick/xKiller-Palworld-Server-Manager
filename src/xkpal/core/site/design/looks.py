"""How the website looks: its theme, letters, corners, surfaces and background, and the style sheet made from them."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ... import colors, themefile
from ...colors import Palette

LOADERS = ("none", "orbit", "ring", "pulse", "bar", "sphere")
TOPS = ("bar", "center", "clear", "none")
MODES = ("system", "light", "dark")
# Each font is one that the device already has, except Inter, which comes with the app.
FONTS = {
    "inter": '"Inter", var(--others), system-ui, sans-serif',
    "system": 'system-ui, -apple-system, "Segoe UI", Roboto, var(--others), sans-serif',
    "round": 'ui-rounded, "SF Pro Rounded", "Arial Rounded MT Bold", "Nunito", var(--others), system-ui, sans-serif',
    "serif": 'ui-serif, "New York", Georgia, "Times New Roman", var(--others), serif',
    "narrow": '"Avenir Next Condensed", "Roboto Condensed", "Arial Narrow", var(--others), system-ui, sans-serif',
    "mono": 'ui-monospace, "SF Mono", "Cascadia Code", Consolas, var(--others), monospace',
}
SPACES = {"tight": 12, "normal": 20, "wide": 32}
SURFACES = ("solid", "glass", "line", "flat")
SHADOWS = {
    "none": "none",
    "soft": "0 1px 2px rgb(0 0 0 / 0.06), 0 6px 20px rgb(0 0 0 / 0.07)",
    "deep": "0 2px 6px rgb(0 0 0 / 0.14), 0 18px 48px rgb(0 0 0 / 0.2)",
}
BACKS = ("plain", "gradient", "landscape", "picture", "video")
USUAL: dict[str, Any] = {
    "theme": "",
    "accent": "",
    "mode": "system",
    "font": "inter",
    "heads": "inter",
    "size": 100,
    "round": 16,
    "space": "normal",
    "surface": "solid",
    "shadow": "soft",
    "wide": 1120,
    "back": "plain",
    "picture": "",
    "film": "",
    "dim": 40,
    "motion": True,
}


def check(varValue: Any) -> dict[str, Any]:
    """The look with only values that are known."""
    from .check import media, number, one_of, words

    dicGiven = varValue if isinstance(varValue, dict) else {}
    strAccent = words(dicGiven.get("accent"), 20)
    return {
        "theme": words(dicGiven.get("theme"), 60),
        "accent": strAccent if strAccent in colors.ACCENTS or colors.is_color(strAccent) else "",
        "mode": one_of(dicGiven.get("mode"), MODES, "system"),
        "font": one_of(dicGiven.get("font"), FONTS, "inter"),
        "heads": one_of(dicGiven.get("heads"), FONTS, "inter"),
        "size": number(dicGiven.get("size"), 100, 85, 130),
        "round": number(dicGiven.get("round"), 16, 0, 36),
        "space": one_of(dicGiven.get("space"), SPACES, "normal"),
        "surface": one_of(dicGiven.get("surface"), SURFACES, "solid"),
        "shadow": one_of(dicGiven.get("shadow"), SHADOWS, "soft"),
        "wide": number(dicGiven.get("wide"), 1120, 640, 1800),
        "back": one_of(dicGiven.get("back"), BACKS, "plain"),
        "picture": media(dicGiven.get("picture")),
        "film": media(dicGiven.get("film")),
        "dim": number(dicGiven.get("dim"), 40, 0, 90),
        "motion": bool(dicGiven.get("motion", True)),
    }


def sheet(dicLook: Mapping[str, Any], tupColors: tuple[Palette, Palette, str]) -> str:
    """The style sheet for a look. Every value in it was checked, so nothing else can get in."""
    objLight, objDark, strOnly = tupColors
    if dicLook["mode"] != "system":
        strOnly = strOnly or dicLook["mode"]
    dblRound = dicLook["round"]
    dicValues = {
        "text-font": FONTS[dicLook["font"]],
        "head-font": FONTS[dicLook["heads"]]
        if dicLook["heads"] != "inter"
        else '"Inter Display", "Inter", var(--others), system-ui, sans-serif',
        "text-size": f"{dicLook['size'] / 100 * 17:.2f}px",
        "round": f"{dblRound}px",
        # What lies inside a card has smaller corners, so that both run side by side.
        "round-in": f"{max(0, min(dblRound, 24) * 0.6):.0f}px",
        "round-button": f"{min(dblRound, 24) * 0.75:.0f}px",
        "gap": f"{SPACES[dicLook['space']]}px",
        "wide": f"{dicLook['wide']}px",
        "shadow": SHADOWS[dicLook["shadow"]],
        "dim": f"{dicLook['dim']}%",
    }
    strValues = " ".join(f"--{strName}: {strValue};" for strName, strValue in dicValues.items())
    return f"{themefile.style_sheet(objLight, objDark, strOnly)}:root {{ {strValues} }}\n"
