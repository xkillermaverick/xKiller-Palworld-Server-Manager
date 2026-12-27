"""Asks the real Steam which older servers it still hands out, and to whom.

Run it with: python tools/real_versions.py <folder to work in>. It needs the network, so it is run at GitHub.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from xkpal.core.layout import SERVER_APP
from xkpal.core.steamcmd import SteamCmd
from xkpal.core.tasks import Task

# From the newest that was replaced to the first ones.
WINDOWS_OLD = ("1836396121091905196", "1255909640202740384", "4441848255153707890", "3449596732872655100")
LINUX_OLD = ("1480973772525600530", "3392720560779800260", "3995671553375425471", "1354752814336157338")


def ask(objSteam: SteamCmd, strDepot: str, strManifest: str) -> None:
    """Asks for one old version, and ends the download as soon as it begins."""
    print(f"== {strDepot} {strManifest}", flush=True)
    prcSteam = subprocess.Popen(
        objSteam._command(["+login", "anonymous", "+download_depot", str(SERVER_APP), strDepot, strManifest, "+quit"]),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
    )
    dblEnd = time.monotonic() + 40
    pthContent = objSteam.pthFolder
    try:
        while prcSteam.poll() is None and time.monotonic() < dblEnd:
            time.sleep(1)
    finally:
        objSteam._end(prcSteam)
    assert prcSteam.stdout is not None
    print(prcSteam.stdout.read().decode("utf-8", errors="replace")[-900:])
    intBytes = sum(pthOne.stat().st_size for pthOne in pthContent.rglob("*") if pthOne.is_file() and strDepot in str(pthOne))
    print(f"-- {intBytes / 1024**2:.0f} MB came", flush=True)


def main() -> None:
    """Asks for all of them."""
    objSteam = SteamCmd(Path(sys.argv[1]).absolute() / "steamcmd")
    objSteam.ensure(Task("probe"))
    subprocess.run(objSteam._command(["+quit"]), check=False, stdin=subprocess.DEVNULL)
    for strManifest in WINDOWS_OLD:
        ask(objSteam, "2394011", strManifest)
    for strManifest in LINUX_OLD:
        ask(objSteam, "2394012", strManifest)


if __name__ == "__main__":
    main()
