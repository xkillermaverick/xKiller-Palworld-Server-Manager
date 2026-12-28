"""Looks at xkillerclan.com from GitHub's computers and writes down what it saw, for apps that cannot reach it.

An app that gets no answer cannot tell if the website is away or if its own computer blocks it. This file tells it. It
is made every two hours by ``.github/workflows/outside.yml`` and read by ``src/xkpal/core/outside.py``.

    python tools/outside.py website.json
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from xkpal import services
from xkpal.core import proof
from xkpal.core.download import DownloadError, fetch_json


def look() -> dict[str, object]:
    """Asks for the settings file like an app does. Only a signed answer counts as one from the website."""
    dicSeen: dict[str, object] = {"looked": int(time.time()), "up": False}
    for intTry in range(3):
        try:
            varAnswer = fetch_json(services.SETTINGS, intLimit=256 * 1024, dblTimeout=20)
            objSigned = proof.read(services.SETTINGS, varAnswer)
        except (DownloadError, proof.NotOurs) as excError:
            print(f"No answer to use: {excError}")
            time.sleep(10 * (intTry < 2))
            continue
        # Nothing but the signed words goes on, so nobody can add something here.
        return {**dicSeen, "up": True, "settings": {"signed": objSigned.strText, "signature": objSigned.strSignature}}
    return dicSeen


def main() -> None:
    """Writes the file."""
    dicSeen = look()
    Path(sys.argv[1]).write_text(json.dumps(dicSeen), encoding="utf-8")
    print("The website works." if dicSeen["up"] else "The website is away.")


if __name__ == "__main__":
    main()
