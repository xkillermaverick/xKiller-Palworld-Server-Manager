"""Reads and writes PalWorldSettings.ini without disturbing anything it does not know.

The game keeps every world setting on one line: ``OptionSettings=(Key=Value,Key="Text",...)``.
"""

from __future__ import annotations

import codecs
from collections.abc import Iterator, Mapping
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


def save(path: Path, options: Mapping[str, str]) -> None:
    try:
        original, encoding = read_text(path)
    except FileNotFoundError:
        original, encoding = "", "utf-8"
    newline = "\r\n" if "\r\n" in original else "\n"
    text = render(options, original).replace("\r\n", "\n").replace("\n", newline)
    write_atomic(path, text.encode(encoding))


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
