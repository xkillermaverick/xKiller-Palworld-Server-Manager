"""Finds what is wrong with a server's settings files, and puts it right.

The server says nothing when it cannot use a setting: it falls back to its own value and later writes that
over the file. Most reports of settings that "do not work" come down to the things checked here.
"""

from __future__ import annotations

import contextlib
import difflib
import re
import stat
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from . import catalog, ini, saves, tuning
from .catalog import Setting, Type
from .layout import ServerLayout
from .process import split_arguments
from .settings import LaunchSettings
from .text import count
from .tuning import EngineConfig
from .worldconfig import WorldConfig

THREADING = ("-useperfthreads", "-noasyncloadingthread", "-usemultithreadfords")
# Names that guides and old generators still hand out.
RENAMED = {
    "busedefenseotherguildplayer": "bEnableDefenseOtherGuildPlayer",
    "bdeathpenalty": "DeathPenalty",
}
_YES, _NO = {"1", "yes", "on"}, {"0", "no", "off"}


@dataclass(frozen=True, slots=True)
class Finding:
    id: str
    title: str
    text: str
    # A judgement call, so it is offered and never picked for the user.
    advice: bool = False
    changes: Mapping[str, str] = field(default_factory=dict)
    drop: tuple[str, ...] = ()
    speed: Mapping[str, object] = field(default_factory=dict)
    start: Mapping[str, object] = field(default_factory=dict)
    # A world whose own settings win over the file.
    world: Path | None = None
    locked: tuple[Path, ...] = ()


def check(layout: ServerLayout, world: WorldConfig, engine: EngineConfig, launch: LaunchSettings) -> list[Finding]:
    """What is wrong now, counting changes that already wait for the next start as made."""
    defaults = world.defaults()
    found = ini.Rescue(dict(world.waiting)) if world.whole else world.found()
    values = {**found.values, **world.waiting}
    result: list[Finding] = []
    if found.damage:
        result.append(
            Finding(
                "damage",
                "The settings line is damaged",
                f"The server cannot read it, so it would use its own values instead: {'; '.join(found.damage)}. "
                f"{count(len(found.values), 'setting')} could still be read and will be kept.",
            )
        )
    result += _elsewhere(layout, values)
    names, renamed = _names(values, defaults)
    result += names
    result += _repeated(found)
    result += _unusable({**values, **renamed})
    result += _missing(values, renamed, defaults)
    result += _clashes(values, defaults, launch)
    result += _locked(layout, engine)
    active = saves.active_world(layout)
    if saves.valid_id(active) and world.world_overrides(folder := layout.worlds / active):
        result.append(
            Finding(
                "world",
                "The world carries its own settings",
                "It came from co-op with a WorldOption.sav file, which wins over World settings. "
                "Fixing this sets the file aside. A running server is restarted.",
                world=folder,
            )
        )
    result += _speed(engine, launch)
    return result


def fix(findings: Sequence[Finding], world: WorldConfig, engine: EngineConfig, launch: LaunchSettings, *, now: bool) -> None:
    for item in findings:
        for path in item.locked:
            with contextlib.suppress(OSError):
                path.chmod(path.stat().st_mode | stat.S_IWUSR)
        for name, value in item.start.items():
            setattr(launch, name, value)
    if any(item.id == "damage" or item.changes or item.drop for item in findings):
        values = {**({} if world.whole else world.found().values), **world.waiting}
        for item in findings:
            for key in item.drop:
                values.pop(key, None)
        for item in findings:
            if item.id != "missing":
                values |= item.changes
        # Last, and only what nothing else brought in.
        for item in findings:
            if item.id == "missing":
                values = {**item.changes, **values}
        world.replace_all(values, now=now)
    speed = {name: value for item in findings for name, value in item.speed.items()}
    if speed:
        (engine.write if now else engine.hold)(speed)


def filled(text: str, names: Mapping[str, str]) -> dict[str, str]:
    """Settings from any text someone copied: a whole file, one line, or a few lines. Only usable values."""
    values = ini.understand(text, {*catalog.BY_KEY, *names}).values
    _, renamed = _names(values, names)
    values |= renamed
    for item in _unusable(values):
        values |= item.changes
    result = {}
    for key, raw in values.items():
        setting = catalog.BY_KEY.get(key)
        if setting is not None:
            with contextlib.suppress(catalog.SettingError):
                result[key] = catalog.to_raw(setting, catalog.to_python(setting, raw))
        elif key in names:
            result[key] = raw
    return result


def _elsewhere(layout: ServerLayout, values: Mapping[str, str]) -> list[Finding]:
    """Settings typed into a file the server does not use."""
    result = []
    with contextlib.suppress(OSError):
        text, _ = ini.read_text(layout.default_world_settings)
        edited = ini.understand(text, catalog.BY_KEY).values
        marks = ("ServerName", "ServerDescription", "ServerPassword", "AdminPassword")
        if any(key in edited and not _plain(key, edited[key]) for key in marks):
            changes = _brought(edited, values)
            if changes:
                result.append(
                    Finding(
                        "example",
                        "Settings were typed into the example file",
                        "DefaultPalWorldSettings.ini is only an example that the server never reads. "
                        f"Fixing this copies {count(len(changes), 'setting')} to the real file.",
                        changes=changes,
                    )
                )
    other = "Linux" if layout.windows else "Windows"
    path = layout.saved / "Config" / f"{other}Server" / "PalWorldSettings.ini"
    if not values:
        with contextlib.suppress(OSError):
            text, _ = ini.read_text(path)
            changes = _brought(ini.understand(text, catalog.BY_KEY).values, values)
            if changes:
                result.append(
                    Finding(
                        "system",
                        f"Your settings are in the folder for {other}",
                        f"This server reads a different folder, so {count(len(changes), 'setting')} "
                        "had no effect. Fixing this copies them over.",
                        changes=changes,
                    )
                )
    return result


def _plain(key: str, raw: str) -> bool:
    setting = catalog.BY_KEY.get(key)
    return setting is not None and catalog.same(setting, raw, setting.default)


def _brought(source: Mapping[str, str], values: Mapping[str, str]) -> dict[str, str]:
    """What differs from the server's own values in one file and was never set in the other."""
    return {
        key: raw
        for key, raw in source.items()
        if key in catalog.BY_KEY and not _plain(key, raw) and (key not in values or _plain(key, values[key]))
    }


def _names(values: Mapping[str, str], defaults: Mapping[str, str]) -> tuple[list[Finding], dict[str, str]]:
    known = {name.lower(): name for name in (*catalog.BY_KEY, *defaults)}
    result: list[Finding] = []
    renamed: dict[str, str] = {}
    for key, raw in values.items():
        if key in catalog.BY_KEY or key in defaults:
            continue
        right = known.get(key.lower())
        if right is not None:
            title, words = f"{key} should be written {right}", "Capital letters matter to some tools that read this file."
        else:
            right = RENAMED.get(key.lower())
            if right is None:
                close = difflib.get_close_matches(key.lower(), known, 1, 0.86)
                right = known[close[0]] if close else None
            title = f"{key} is not a setting"
            words = f"It looks like {right} was meant, so the server ignores it."
        if right is None:
            # Without the example file of the installed version, it may just be newer than this app.
            if defaults:
                words = "The server does not have it, so it does nothing. Fixing this takes it out."
                result.append(Finding(f"name:{key}", title, words, advice=True, drop=(key,)))
            continue
        changes = {}
        if right not in values or _plain(right, values[right]):
            changes[right] = renamed[right] = raw
        result.append(Finding(f"name:{key}", title, words, changes=changes, drop=(key,)))
    return result, renamed


def _repeated(found: ini.Rescue) -> list[Finding]:
    result = []
    for key, all_values in found.repeated.items():
        if key in catalog.SECRET_KEYS or len(set(all_values)) == 1:
            words = "The last one is kept."
        else:
            words = f"The values are {', '.join(all_values)}. The last one is kept."
        title = f"{key} is in the file {len(all_values)} times"
        result.append(Finding(f"twice:{key}", title, words, changes={key: all_values[-1]}))
    return result


def _number(raw: str) -> float | None:
    """The number someone meant by ``2x``, ``1,5`` or ``150%``."""
    match = re.fullmatch(r"\s*([+-]?\d+(?:[.,]\d+)?|[+-]?[.,]\d+)\s*(%|[a-z]*)\s*", raw, re.IGNORECASE)
    if match is None:
        return None
    number = float(match[1].replace(",", "."))
    return number / 100 if match[2] == "%" else number


def _unusable(values: Mapping[str, str]) -> list[Finding]:
    result = []
    for key, raw in values.items():
        setting = catalog.BY_KEY.get(key)
        if setting is None:
            continue
        problem = _value(setting, raw)
        if problem is not None:
            words, new, advice = problem
            result.append(Finding(f"value:{key}", f"{setting.label}: {words}", _say(setting, new), advice, {key: new}))
    return result


def _say(setting: Setting, raw: str) -> str:
    if setting.type is Type.SECRET:
        return "Fixing this keeps the password and writes it the way the server reads it."
    value = catalog.to_python(setting, raw)
    if isinstance(value, bool):
        return f"Fixing this makes it {'on' if value else 'off'}."
    if isinstance(value, list):
        return f"Fixing this makes it {', '.join(value) or 'empty'}."
    if isinstance(value, float):
        return f"Fixing this makes it {value:g}."
    return f"Fixing this makes it {dict(setting.choices).get(str(value), value) or 'empty'}."


def _value(setting: Setting, raw: str) -> tuple[str, str, bool] | None:
    """What is wrong with one value, what it should be, and whether that is only a guess."""
    raw = raw.strip()
    inside = ini.unquote(raw).strip()
    quoted = raw.startswith('"')
    match setting.type:
        case Type.INT | Type.RATE:
            number = _number(inside)
            if number is None:
                return f"{raw[:40] or 'nothing'} is not a number", setting.default, False
            low, high = setting.minimum, setting.maximum
            if low is not None and number < low:
                return f"{number:g} is below the lowest allowed, {low:g}", catalog.to_raw(setting, low), False
            if high is not None and number > high:
                return f"{number:g} is above the highest allowed, {high:g}", catalog.to_raw(setting, high), False
            if quoted or not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)", raw):
                return "the number is not written the way the server reads it", catalog.to_raw(setting, number), False
        case Type.BOOL:
            word = inside.lower()
            if word in ("true", "false") and not quoted:
                return None
            if word in _YES | _NO | {"true", "false"}:
                return f"{raw} should be True or False", str(word in _YES or word == "true"), False
            return f"{raw[:40] or 'nothing'} is neither True nor False", setting.default, False
        case Type.CHOICE:
            names = {name.lower(): name for name, _ in setting.choices}
            if inside.lower() in names:
                return ("it should not be in quotation marks", names[inside.lower()], False) if quoted else None
            close = difflib.get_close_matches(inside.lower(), names, 1, 0.75)
            new = names[close[0]] if close else setting.default
            return f"{inside[:40] or 'nothing'} is not one of the choices", new, bool(inside) and not close
        case Type.PLATFORMS | Type.LIST:
            value = catalog.to_python(setting, raw)
            assert isinstance(value, list)
            if setting.type is Type.PLATFORMS and not value:
                return "nobody is allowed to join", setting.default, False
            if value and not raw.startswith("("):
                return "the brackets are missing", catalog.to_raw(setting, value), False
        case _:
            if len(raw) < 2 or not (quoted and raw.endswith('"')):
                return "text has to be in quotation marks", ini.quote(inside.replace('"', "").replace("\n", " ")), False
    return None


def _missing(values: Mapping[str, str], renamed: Mapping[str, str], defaults: Mapping[str, str]) -> list[Finding]:
    result = []
    wanted = defaults or {setting.key: setting.default for setting in catalog.SETTINGS}
    # An example file that lists only a few settings is not a list of all of them.
    changes = {
        key: catalog.BY_KEY[key].default if key in catalog.BY_KEY else raw
        for key, raw in wanted.items()
        if key not in values and key not in renamed
    }
    if changes:
        title = f"{count(len(changes), 'setting is', 'settings are')} missing from the file"
        result.append(
            Finding(
                "missing",
                title if values else "The settings file is empty",
                "The server uses its own values for them. Fixing this writes those values in, so nothing is left out.",
                changes=changes,
            )
        )
    offered, allowed = (
        catalog.to_python(catalog.BY_KEY["CrossplayPlatforms"], source.get("CrossplayPlatforms", ""))
        for source in (defaults, values)
    )
    assert isinstance(offered, list) and isinstance(allowed, list)
    left_out = [name for name in offered if name not in allowed]
    if allowed and left_out:
        result.append(
            Finding(
                "platforms",
                f"Players on {' and '.join(left_out)} cannot join",
                "The installed version of the server allows them, but this file does not. Files from before an update "
                "often leave out a new platform.",
                advice=True,
                changes={"CrossplayPlatforms": catalog.to_raw(catalog.BY_KEY["CrossplayPlatforms"], [*allowed, *left_out])},
            )
        )
    return result


def _clashes(values: Mapping[str, str], defaults: Mapping[str, str], launch: LaunchSettings) -> list[Finding]:
    result = []

    def on(key: str) -> bool:
        return values.get(key, "").strip().lower() == "true"

    def port(key: str) -> int:
        return int(catalog.to_python(catalog.BY_KEY[key], values.get(key, "")))  # type: ignore[arg-type]

    if on("RESTAPIEnabled") and on("RCONEnabled") and port("RESTAPIPort") == port("RCONPort"):
        rcon = "25575" if port("RESTAPIPort") != 25575 else "25576"
        result.append(
            Finding(
                "ports",
                f"The REST API and RCON both use port {port('RCONPort')}",
                f"Only one of them can. Fixing this moves RCON to {rcon}.",
                changes={"RCONPort": rcon},
            )
        )
    if (level := values.get("Difficulty", "None")).lower() in ("casual", "normal", "hard"):
        result.append(
            Finding(
                "difficulty",
                f"Difficulty is set to {level}",
                "Guides disagree on whether this replaces your own rates on a server. Custom is the safe choice.",
                advice=True,
                changes={"Difficulty": "None"},
            )
        )
    return result


def _locked(layout: ServerLayout, engine: EngineConfig) -> list[Finding]:
    locked = []
    for path in (layout.world_settings, engine.path):
        with contextlib.suppress(OSError):
            if not path.stat().st_mode & stat.S_IWUSR:
                locked.append(path)
    if not locked:
        return []
    return [
        Finding(
            "locked",
            f"{' and '.join(path.name for path in locked)} cannot be changed",
            "Marked as read-only, often to stop the server from writing over it. This app applies changes while the "
            "server is closed, so that is not needed.",
            locked=tuple(locked),
        )
    ]


def _speed(engine: EngineConfig, launch: LaunchSettings) -> list[Finding]:
    result = []
    lost = tuning.misplaced(engine.text())
    wanted = engine.wanted()
    if lost and not engine.waiting:
        rate = lost if tuning.LOWEST <= lost <= tuning.HIGHEST and not wanted.tick_rate else wanted.tick_rate
        result.append(
            Finding(
                "place",
                "The tick rate is in the wrong place",
                f"Engine.ini has {lost} under a heading where the server never looks. Fixing this moves it.",
                speed={"tick_rate": rate},
            )
        )
    if wanted.tick_rate > tuning.HIGHEST:
        words = "The server cannot keep that up. Fixing this goes back to its own 60."
        result.append(Finding("rate", f"The tick rate is {wanted.tick_rate}", words, speed={"tick_rate": 0}))
    elif 0 < wanted.tick_rate < tuning.NORMAL:
        result.append(
            Finding(
                "rate",
                f"The server is held to {wanted.tick_rate} ticks a second",
                "Its own speed is 60. A lower one saves processor time but makes fights and movement less smooth.",
                advice=True,
                speed={"tick_rate": 0},
            )
        )
    with contextlib.suppress(Exception):
        typed = split_arguments(launch.extra)
        kept = [word for word in typed if word.lower() not in THREADING]
        if launch.performance_flags or len(kept) != len(typed):
            start: dict[str, object] = {"performance_flags": False}
            if len(kept) != len(typed):
                start["extra"] = _join(kept)
            result.append(
                Finding(
                    "threads",
                    "The multithreading options are on",
                    "They helped older versions. Since 1.0, Pocketpair says leaving them out may run better.",
                    advice=True,
                    start=start,
                )
            )
        rest = [word for word in typed if not word.lower().startswith("-port=")]
        if len(rest) != len(typed):
            result.append(
                Finding(
                    "port",
                    "The game port is set twice",
                    f"Server setup says {launch.port}, and the extra start options have their own. "
                    "Fixing this keeps the one in Server setup.",
                    start={"extra": _join(rest)},
                )
            )
    return result


def _join(words: Sequence[str]) -> str:
    return " ".join(f'"{word}"' if " " in word else word for word in words)
