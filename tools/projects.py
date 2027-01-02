"""Shows what is new in projects on GitHub that the app uses or that there is something to learn from.

    python tools/projects.py 2026-12-15 owner/project owner/project ...

For each one: what it is, its license, the newest version with its files, and what changed since that day. With a plus
before its name only its description page is shown.
"""

from __future__ import annotations

import base64
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from xkpal.core.download import DownloadError, fetch_json

_API = "https://api.github.com/repos/"


def _ask(strWay: str) -> Any:
    """One answer of GitHub, or nothing when it has none."""
    try:
        return fetch_json(_API + strWay, intLimit=32 * 1024**2)
    except DownloadError as excError:
        print(f"   ({excError})")
        return None


def show(strProject: str, strSince: str) -> None:
    """One project."""
    dicAbout = _ask(strProject)
    if not isinstance(dicAbout, dict):
        print(f"## {strProject}: not there")
        return
    strLicense = (dicAbout.get("license") or {}).get("spdx_id") or "no license"
    strPushed = str(dicAbout.get("pushed_at") or "")[:10]
    print(f"## {dicAbout['full_name']} | {dicAbout.get('stargazers_count')} stars | {strLicense} | changed {strPushed}")
    print(f"   {dicAbout.get('description') or ''}")
    lstVersions = _ask(f"{strProject}/releases?per_page=8") or []
    for intAt, dicOne in enumerate(lstVersions):
        strDay = str(dicOne.get("published_at") or "")[:10]
        if intAt and strDay < strSince:
            break
        print(f"   {dicOne.get('tag_name')} of {strDay}{' (test)' if dicOne.get('prerelease') else ''}")
        if not intAt:
            print("     files:", ", ".join(f"{dicFile['name']} ({dicFile['size']})" for dicFile in dicOne["assets"][:30]))
        if strDay >= strSince:
            print("     " + str(dicOne.get("body") or "")[:9000].replace("\n", "\n     "))
    if strPushed >= strSince:
        for dicOne in (_ask(f"{strProject}/commits?since={strSince}T00:00:00Z&per_page=40") or [])[:40]:
            print("   -", dicOne["commit"]["committer"]["date"][:10], dicOne["commit"]["message"].splitlines()[0][:160])


def describe(strProject: str) -> None:
    """The page a project shows first, without its pictures."""
    dicPage = _ask(f"{strProject}/readme")
    if isinstance(dicPage, dict):
        strPage = base64.b64decode(dicPage.get("content") or "").decode("utf-8", "replace")
        strPage = re.sub(r"!\[[^\]]*\]\([^)]*\)|<[^>]+>|\]\([^)]*\)", "", strPage)
        print(f"## {strProject}\n{strPage[:14000]}")


def main() -> None:
    """All of them, one after the other."""
    for strProject in sys.argv[2:]:
        if strProject.startswith("+"):
            describe(strProject[1:])
        else:
            show(strProject, sys.argv[1])


if __name__ == "__main__":
    main()
