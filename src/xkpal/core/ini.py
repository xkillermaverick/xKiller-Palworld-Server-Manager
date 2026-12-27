"""Reads and writes PalWorldSettings.ini without disturbing anything it does not know.

The game keeps every world setting on one line: ``OptionSettings=(Key=Value,Key="Text",...)``.
"""

from __future__ import annotations

import codecs
import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .files import write_atomic

SECTION = "/Script/Pal.PalGameWorldSettings"
OPTION = "OptionSettings"


class IniError(ValueError):
    pass


def read_text(path: Path) -> tuple[str, str]:
    """Return the text and the encoding it was stored in."""
    data = path.read_bytes()
    for mark, name in (
        (codecs.BOM_UTF8, "utf-8-sig"),
        (codecs.BOM_UTF16_LE, "utf-16"),
        (codecs.BOM_UTF16_BE, "utf-16"),
    ):
        if data.startswith(mark):
            return data.decode(name), name
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), "utf-8"


def split_options(text: str) -> Iterator[tuple[str, str]]:
    """Split ``A=1,B="x,y",C=(D,E)`` into pairs, minding quotes and nested brackets."""
    depth = 0
    quoted = False
    start = 0
    for index, character in enumerate(text):
        if character == '"':
            quoted = not quoted
        elif quoted:
            continue
        elif character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth < 0:
                raise IniError("There is an extra closing bracket in the settings line.")
        elif character == "," and depth == 0:
            yield from _pair(text[start:index])
            start = index + 1
    if quoted:
        raise IniError("A quotation mark is never closed in the settings line.")
    if depth:
        raise IniError("A bracket is never closed in the settings line.")
    yield from _pair(text[start:])


def _pair(chunk: str) -> Iterator[tuple[str, str]]:
    chunk = chunk.strip()
    if not chunk:
        return
    key, separator, value = chunk.partition("=")
    if not separator or not key.strip():
        raise IniError(f"Could not understand this part of the settings line: {chunk[:60]}")
    yield key.strip(), value.strip()


def _find_block(text: str) -> tuple[int, int, int, int] | None:
    """Locate the option line: (line start, value start, value end, line end)."""
    section = ""
    position = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1]
        elif section.lower() == SECTION.lower() and stripped.lower().startswith(OPTION.lower()):
            equals = line.index("=") if "=" in line else -1
            opening = line.find("(", equals)
            if equals < 0 or opening < 0:
                raise IniError("The settings line has no opening bracket.")
            value_start = position + opening + 1
            value_end = _closing_bracket(text, value_start)
            line_end = value_end + 1
            while line_end < len(text) and text[line_end] not in "\r\n":
                line_end += 1
            return position, value_start, value_end, line_end
        position += len(line)
    return None


def _closing_bracket(text: str, start: int) -> int:
    depth = 1
    quoted = False
    for index in range(start, len(text)):
        character = text[index]
        if character == '"':
            quoted = not quoted
        elif not quoted and character == "(":
            depth += 1
        elif not quoted and character == ")":
            depth -= 1
            if depth == 0:
                return index
    raise IniError("The settings line is cut off: its closing bracket is missing.")


def parse(text: str) -> dict[str, str]:
    """Raw values by key. An empty or untouched file gives an empty result."""
    block = _find_block(text)
    if block is None:
        return {}
    return dict(split_options(text[block[1] : block[2]].replace("\r", "").replace("\n", "")))


def render(options: Mapping[str, str], original: str = "") -> str:
    line = f"{OPTION}=(" + ",".join(f"{key}={value}" for key, value in options.items()) + ")"
    block = _find_block(original)
    if block is not None:
        return original[: block[0]] + line + original[block[3] :]
    lines = original.splitlines()
    for index, existing in enumerate(lines):
        if existing.strip().lower() == f"[{SECTION}]".lower():
            lines.insert(index + 1, line)
            return "\n".join(lines) + "\n"
    prefix = original.rstrip()
    return (prefix + "\n\n" if prefix else "") + f"[{SECTION}]\n{line}\n"


def load(path: Path) -> dict[str, str]:
    try:
        text, _ = read_text(path)
    except FileNotFoundError:
        return {}
    return parse(text)


@dataclass(slots=True)
class Rescue:
    """What could be read from a settings file, however damaged, and what was wrong with it."""

    values: dict[str, str] = field(default_factory=dict)
    damage: list[str] = field(default_factory=list)
    repeated: dict[str, list[str]] = field(default_factory=dict)


_CURLY = str.maketrans({"\u201c": '"', "\u201d": '"', "\u201e": '"', "\u00a0": " "})
# These hold several words, so without their brackets the commas between them look like the next setting.
_LISTS = ("crossplayplatforms", "denytechnologylist")
_CURLY_QUOTES = ("\u201c", "\u201d", "\u201e")
_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
_HEADER = re.compile(r"^[ \t]*\[[^\]\r\n]+\][ \t]*$", re.MULTILINE)


def understand(text: str, names: Collection[str]) -> Rescue:
    """What the file says, read strictly when it is sound and as its owner meant it when it is not."""
    try:
        block = _find_block(text)
        if block is not None:
            inside = text[block[1] : block[2]]
            pairs = list(split_options(inside))
            sound = "\n" not in inside.strip() and not any(
                value[:1] in _CURLY_QUOTES or (value[:1] not in ('"', "(") and "=" in value) for _, value in pairs
            )
            if sound:
                return _gather(pairs, [])
    except IniError:
        pass
    return rescue(text, names)


def _gather(pairs: Iterable[tuple[str, str]], damage: Iterable[str]) -> Rescue:
    found = Rescue(damage=list(dict.fromkeys(damage)))
    for key, value in pairs:
        if key in found.values:
            found.repeated.setdefault(key, [found.values[key]]).append(value)
        found.values[key] = value
    return found


def rescue(text: str, names: Collection[str]) -> Rescue:
    """Read a damaged settings file the way its owner meant it.

    The server gives up on the whole line at the first mistake, and says nothing. This looks for every
    ``Name=`` instead, so one stray character costs nothing. ``names`` are the settings that exist, which
    is how a text that was never closed is told apart from the setting after it.
    """
    damage: list[str] = []
    before = text.replace("\r\n", "\n").replace("\r", "\n")
    plain = before.translate(_CURLY)
    if plain != before:
        damage.append("it has curly quotation marks")
    start = re.search(rf"^[ \t]*{OPTION}\b", plain, re.IGNORECASE | re.MULTILINE)
    header = re.search(re.escape(f"[{SECTION}]"), plain, re.IGNORECASE)
    if start is not None:
        body = plain[start.end() :]
        if header is None or header.start() > start.start():
            damage.append("the heading above the line is missing")
    else:
        # Some guides tell people to write one setting per line, which the server does not read.
        body = plain[header.end() :] if header is not None else plain
    if after := _HEADER.search(body):
        body = body[: after.start()]
    body = body.strip()
    if start is not None:
        if body.startswith("="):
            body = body[1:].lstrip()
        else:
            damage.append("the equals sign after OptionSettings is missing")
        if body.startswith("("):
            body = body[1:]
        else:
            damage.append("the opening bracket is missing")
    known = {name.lower() for name in names}
    pairs, closed = _pick(body, known, damage)
    if not any(key.lower() in known for key, _ in pairs):
        return Rescue()
    if start is None:
        damage.append("the settings are not inside an OptionSettings line")
    elif not closed:
        damage.append("the closing bracket is missing")
    return _gather(pairs, damage)


def _pick(body: str, names: Collection[str], damage: list[str]) -> tuple[list[tuple[str, str]], bool]:
    """Every pair in the line, and whether its closing bracket was found."""
    pairs: list[tuple[str, str]] = []
    at = 0
    following = re.compile(rf"[,\s)]\s*({_NAME})\s*=")

    def next_name(place: int) -> int:
        for match in following.finditer(body, place):
            if match[1].lower() in names:
                return match.start()
        return len(body)

    begin = re.compile(rf"({_NAME})[ \t]*=[ \t]*")
    while match := begin.search(body, at):
        between = body[at : match.start()]
        if pairs and "," not in between:
            damage.append("a comma is missing")
        if "\n" in between and pairs:
            damage.append("the line is split over several lines")
        if ";" in between or "#" in between:
            damage.append("there are notes inside the line")
        place = match.end()
        if body[place : place + 1] == '"':
            quote, limit = body.find('"', place + 1), len(body)
            opens = re.search(rf"({_NAME})\s*=\s*$", body[place + 1 : quote]) if quote >= 0 else None
            if quote < 0 or (opens and opens[1].lower() in names):
                limit = next_name(place + 1)
                damage.append("a quotation mark is missing")
                value, at = body[place + 1 : limit].rstrip(" ,\n\t").removesuffix(")"), limit
            else:
                value, at = body[place + 1 : quote], quote + 1
            if "\n" in value:
                damage.append("the line is split over several lines")
            value = '"' + " ".join(value.split("\n")).strip() + '"'
        elif body[place : place + 1] == "(":
            bracket, limit = body.find(")", place), next_name(place)
            if bracket < 0 or bracket > limit:
                damage.append("a bracket is missing")
                value, at = body[place:limit].rstrip(" ,\n\t") + ")", limit
            else:
                value, at = body[place : bracket + 1], bracket + 1
            value = "".join(value.split())
        elif match[1].lower() in _LISTS and (
            words := re.compile(r"\w+(?:[ \t]*,[ \t]*\w+(?![ \t]*=)\b)+").match(body, place)
        ):
            damage.append("a bracket is missing")
            value, at = "(" + "".join(words[0].split()) + ")", words.end()
        else:
            ends = re.compile(r"[,)\n;]").search(body, place)
            limit = min(ends.start() if ends else len(body), next_name(place))
            value, at = body[place:limit].strip(), limit
            # 1,5 is how much of Europe writes 1.5. The rest of it would otherwise look like a lost piece.
            tail = re.compile(r",(\d+)[ \t]*(?=[,)\n]|$)").match(body, at)
            if tail and re.fullmatch(r"-?\d+", value):
                damage.append("a number uses a comma for its decimal point")
                value, at = f"{value}.{tail[1]}", tail.end()
        pairs.append((match[1], value))
    return pairs, ")" in body[at:]


def save(path: Path, options: Mapping[str, str]) -> None:
    try:
        original, encoding = read_text(path)
    except FileNotFoundError:
        original, encoding = "", "utf-8"
    newline = "\r\n" if "\r\n" in original else "\n"
    try:
        text = render(options, original)
    except IniError:
        text = render(options, _without_settings(original))
    text = text.replace("\r\n", "\n").replace("\n", newline)
    write_atomic(path, text.encode(encoding))


def _without_settings(text: str) -> str:
    """Everything but a damaged settings section, whose end cannot be trusted to any bracket."""
    lines, kept, inside = text.replace("\r\n", "\n").split("\n"), [], False
    for line in lines:
        if _HEADER.fullmatch(line):
            inside = line.strip().lower() == f"[{SECTION}]".lower()
        elif line.strip().lower().startswith(OPTION.lower()):
            inside = True
        if not inside:
            kept.append(line)
    return "\n".join(kept)


def quote(value: str) -> str:
    if '"' in value or "\n" in value or "\r" in value:
        raise IniError('Text settings cannot contain a quotation mark (") or a line break.')
    return f'"{value}"'


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1]
    return value


def read_simple(path: Path, key: str) -> str | None:
    """Read ``key=value`` from an ordinary ini file such as GameUserSettings.ini."""
    try:
        text, _ = read_text(path)
    except OSError:
        return None
    for line in text.splitlines():
        name, separator, value = line.partition("=")
        if separator and name.strip().lower() == key.lower():
            return value.strip()
    return None


def write_simple(path: Path, section: str, key: str, value: str) -> None:
    try:
        text, encoding = read_text(path)
    except FileNotFoundError:
        text, encoding = "", "utf-8"
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    for index, line in enumerate(lines):
        name, separator, _ = line.partition("=")
        if separator and name.strip().lower() == key.lower():
            lines[index] = f"{key}={value}"
            break
    else:
        header = f"[{section}]"
        try:
            index = next(i for i, line in enumerate(lines) if line.strip().lower() == header.lower())
        except StopIteration:
            lines.append(header)
            index = len(lines) - 1
        lines.insert(index + 1, f"{key}={value}")
    write_atomic(path, (newline.join(lines) + newline).encode(encoding))


def section_values(text: str, section: str) -> dict[str, str]:
    """One section of an ordinary ini file, by the names as written. The last of a repeated name counts."""
    values: dict[str, str] = {}
    inside = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            inside = line[1:-1].strip().lower() == section.lower()
        elif inside and "=" in line and not line.startswith(";"):
            name, _, value = line.partition("=")
            values[name.strip()] = value.partition(";")[0].strip()
    return values


def change_section(text: str, section: str, changes: Mapping[str, str | None]) -> str:
    """Set or remove names in one section and leave every other line, repeated names included, as it is."""
    wanted = {name.lower() for name in changes}
    header = f"[{section}]"
    kept: list[str] = []
    first: int | None = None
    inside = False
    for line in text.splitlines():
        bare = line.strip()
        if bare.startswith("[") and bare.endswith("]"):
            inside = bare[1:-1].strip().lower() == section.lower()
            if inside and first is None:
                first = len(kept)
        elif inside and "=" in bare and bare.partition("=")[0].strip().lower() in wanted:
            continue
        kept.append(line)
    added = [f"{name}={value}" for name, value in changes.items() if value is not None]
    if added and first is None:
        while kept and not kept[-1].strip():
            kept.pop()
        kept += ([""] if kept else []) + [header]
        first = len(kept) - 1
    if first is not None:
        kept[first + 1 : first + 1] = added
        rest = kept[first + 1 :]
        end = next((index for index, line in enumerate(rest) if line.strip().startswith("[")), len(rest))
        if not any(line.strip() for line in rest[:end]):
            del kept[first : first + 1 + end]
            while first and first == len(kept) and not kept[-1].strip():
                kept.pop()
                first -= 1
    return "\n".join(kept) + ("\n" if kept else "")
