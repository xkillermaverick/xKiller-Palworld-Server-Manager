"""Makes the list of the other games: what starts each server, its ports, its settings and how it talks.

    python tools/build_games.py GAMES.json SETTINGS.json

Both files come from the templates of AMP (github.com/CubeCoders/AMPTemplates, MIT License, CubeCoders Limited and the
AMP community), turned into plain facts. Here they become one packed file, and the patterns become ones Python knows.
"""

from __future__ import annotations

import json
import lzma
import re
import sys
from pathlib import Path
from typing import Any

TARGET = Path(__file__).resolve().parents[1] / "src/xkpal/assets/games.json.xz"
# Patterns that tell from a line of the log who came, who left, who wrote, and that the server is ready.
_PATTERNS = ("ready", "in", "out", "chat")


def pattern(strText: str) -> str:
    """A pattern the way Python writes it. An unusable one becomes nothing, so that no log can break the app."""
    dicSeen: dict[str, int] = {}

    def once(mchName: re.Match[str]) -> str:
        """Python wants every name only once, so the second one gets a number."""
        intTimes = dicSeen[mchName[1]] = dicSeen.get(mchName[1], 0) + 1
        return f"(?P<{mchName[1]}{intTimes if intTimes > 1 else ''}>"

    strMine = re.sub(r"\(\?<(\w+)>", once, strText).replace(r"\z", r"\Z")
    try:
        re.compile(strMine)
    except re.error as excError:
        print(f"left out: {strText} ({excError})")
        return ""
    return strMine


def main() -> int:
    """Puts both lists together."""
    dicGames = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    dicSettings = json.loads(Path(sys.argv[2]).read_text("utf-8"))["games"]
    lstAll: list[dict[str, Any]] = []
    for dicGame in dicGames["games"]:
        dicMore = dicSettings.get(dicGame["id"], {})
        dicMore |= {strKey: pattern(dicMore[strKey]) for strKey in _PATTERNS if dicMore.get(strKey)}
        lstAll.append({**dicGame, "form": dicMore})
    bytAll = json.dumps({"from": dicGames["from"], "games": lstAll}, ensure_ascii=False, separators=(",", ":")).encode()
    TARGET.write_bytes(lzma.compress(bytAll, preset=9 | lzma.PRESET_EXTREME))
    print(f"{len(lstAll)} games, {TARGET.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
