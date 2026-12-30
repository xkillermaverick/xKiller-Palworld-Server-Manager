"""The files that search engines, AI services and others look for at every website, and good first versions of them.

What robots.txt says is a request. Most services follow it, and nobody can make the others do so.
"""

from __future__ import annotations

import html
import json
import re
import struct
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..settings import WebsiteSettings
from .rights import walk

ROBOTS, LLMS, SECURITY, SITEMAP, LOST = "robots.txt", "llms.txt", ".well-known/security.txt", "sitemap.xml", "404.html"
ICON, MANIFEST, HUMANS, ADS = "favicon.ico", "site.webmanifest", "humans.txt", "ads.txt"
# The pictures made from one, by their size: for browser tabs, for iPhones, and two for the manifest.
PICTURES = {48: ICON, 180: "apple-touch-icon.png", 192: "icon-192.png", 512: "icon-512.png"}
# Who robots.txt lets in.
EVERYONE, NO_TRAINING, NOBODY = "everyone", "no_training", "nobody"
# The names under which services come that collect texts to train an AI with.
_COLLECTORS = (
    "Amazonbot", "Applebot-Extended", "Bytespider", "CCBot", "ClaudeBot", "Google-Extended", "GPTBot", "meta-externalagent",
)  # fmt: skip
_MOST = 2000  # Pages in a list. A larger website has a program that makes its own.
_SOON = timedelta(days=30)


@dataclass(frozen=True, slots=True)
class RootFile:
    """One of the files, and what it is for."""

    strFile: str
    strText: str
    # What somebody has to say first, or nothing.
    strAsks: str = ""


ALL = (
    RootFile(ROBOTS, "Asks search engines and AI services what they may use.", "robots"),
    RootFile(SITEMAP, "Helps search engines find every page.", "address"),
    RootFile(LLMS, "Tells AI services in short what the website is about.", "about"),
    RootFile(SECURITY, "Says where somebody can report a security hole.", "contact"),
    RootFile(LOST, "What visitors see when a page is not there."),
    RootFile(ICON, "The small picture in browser tabs and on phones.", "picture"),
    RootFile(MANIFEST, "Lets phones keep the website like an app.", "line"),
    RootFile(HUMANS, "Says who made the website.", "people"),
    RootFile(ADS, "Says who may sell ads on the website.", "ads"),
)


def file(objSite: WebsiteSettings, objFile: RootFile) -> Path:
    """Where it belongs."""
    return Path(objSite.strFolder) / objFile.strFile


def ends(objSite: WebsiteSettings) -> datetime | None:
    """Until when security.txt counts. It has to say that, and nobody believes one that is over."""
    pthFile = Path(objSite.strFolder) / SECURITY
    try:
        objFound = re.search(r"^Expires:\s*(\S+)", pthFile.read_text("utf-8", "replace"), re.IGNORECASE | re.MULTILINE)
        dtmEnd = datetime.fromisoformat(objFound[1]) if objFound is not None else None
    except (OSError, ValueError):
        return None
    return dtmEnd.replace(tzinfo=UTC) if dtmEnd is not None and dtmEnd.tzinfo is None else dtmEnd


def runs_out(objSite: WebsiteSettings) -> bool:
    """Says if security.txt has to be made again soon."""
    dtmEnd = ends(objSite)
    return dtmEnd is not None and dtmEnd - datetime.now(UTC) < _SOON


def _home(objSite: WebsiteSettings) -> str:
    """The address the files give. Without a name it is only this computer's."""
    return f"https://{objSite.strAddress}" if objSite.strAddress else f"http://localhost:{objSite.intPort}"


def _pages(objSite: WebsiteSettings) -> list[tuple[str, str]]:
    """Every page that is a file: its address and its title."""
    pthFolder, lstPages = Path(objSite.strFolder), []
    for pthOne in sorted(walk(pthFolder)):
        strName = pthOne.relative_to(pthFolder).as_posix()
        if (
            pthOne.suffix.lower() not in (".html", ".htm")
            or strName == LOST
            or "/." in f"/{strName}"
            or not pthOne.is_file()
        ):
            continue
        objTitle = re.search(r"<title[^>]*>(.*?)</title>", pthOne.read_text("utf-8", "replace"), re.IGNORECASE | re.DOTALL)
        strTitle = " ".join(html.unescape(objTitle[1]).split()) if objTitle is not None else ""
        strPath = "/" + re.sub(r"(^|/)index\.html?$", r"\1", strName)
        lstPages.append((strPath, strTitle or pthOne.stem))
        if len(lstPages) >= _MOST:
            break
    return lstPages


def _robots(objSite: WebsiteSettings, strWho: str) -> str:
    """Who may read the website, in the words of https://www.rfc-editor.org/rfc/rfc9309 and https://contentsignals.org"""
    if strWho == NOBODY:
        return "User-agent: *\nDisallow: /\n"
    strSignal = "Content-Signal: search=yes, ai-input=yes, ai-train=no\n" if strWho == NO_TRAINING else ""
    strText = f"User-agent: *\n{strSignal}Allow: /\n"
    if strWho == NO_TRAINING:
        strText += "\n" + "".join(f"User-agent: {strName}\n" for strName in _COLLECTORS) + "Disallow: /\n"
    strMap = "wp-sitemap.xml" if (Path(objSite.strFolder) / "wp-includes").is_dir() else SITEMAP
    return f"{strText}\nSitemap: {_home(objSite)}/{strMap}\n"


def _sitemap(objSite: WebsiteSettings, _strSaid: str) -> str:
    """Every page, in the words of https://www.sitemaps.org"""
    strLines = "".join(
        f"  <url><loc>{html.escape(_home(objSite) + strPath)}</loc></url>\n" for strPath, _strTitle in _pages(objSite)
    )
    strHead = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    return f"{strHead}{strLines}</urlset>\n"


def _llms(objSite: WebsiteSettings, strSaid: str) -> str:
    """The website in short, the way https://llmstxt.org wants it."""
    strPages = "".join(f"- [{strTitle}]({_home(objSite)}{strPath})\n" for strPath, strTitle in _pages(objSite))
    return f"# {objSite.strName}\n\n> {strSaid}\n" + (f"\n## Pages\n\n{strPages}" if strPages else "")


def _security(objSite: WebsiteSettings, strSaid: str) -> str:
    """Whom to tell about a hole, the way https://www.rfc-editor.org/rfc/rfc9116 wants it."""
    strContact = strSaid if re.match(r"(https|mailto|tel):", strSaid, re.IGNORECASE) else f"mailto:{strSaid}"
    dtmEnd = (datetime.now(UTC) + timedelta(days=364)).replace(hour=0, minute=0, second=0, microsecond=0)
    strText = f"Contact: {strContact}\nExpires: {dtmEnd:%Y-%m-%dT%H:%M:%SZ}\n"
    return strText + (f"Canonical: {_home(objSite)}/{SECURITY}\n" if objSite.strAddress else "")


def _lost(objSite: WebsiteSettings, _strSaid: str) -> str:
    """A quiet page with a way back, in the colors of the visitor's device."""
    strName = html.escape(objSite.strName)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>Page not found - {strName}</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ display: grid; min-height: 100dvh; margin: 0; place-content: center; padding: 24px; text-align: center;
  font: 17px/1.5 system-ui, sans-serif; box-sizing: border-box; }}
h1 {{ margin: 0 0 8px; font-size: 28px; line-height: 1.2; }}
p {{ margin: 0 0 24px; }}
</style>
</head>
<body>
<h1>This page is not here</h1>
<p>It may have moved, or the address has a typo.</p>
<a href="/">Go to {strName}</a>
</body>
</html>
"""


def _manifest(objSite: WebsiteSettings, _strSaid: str) -> str:
    """The website as an app, in the words of https://www.w3.org/TR/appmanifest"""
    dicAll: dict[str, object] = {"name": objSite.strName, "start_url": "/", "display": "standalone"}
    lstIcons = [
        {"src": f"/{PICTURES[intSize]}", "sizes": f"{intSize}x{intSize}", "type": "image/png"}
        for intSize in (192, 512)
        if (Path(objSite.strFolder) / PICTURES[intSize]).is_file()
    ]
    return json.dumps(dicAll | ({"icons": lstIcons} if lstIcons else {}), ensure_ascii=False, indent=2) + "\n"


def _humans(objSite: WebsiteSettings, strSaid: str) -> str:
    """The people behind the website, the way https://humanstxt.org wants it."""
    return f"/* TEAM */\n{strSaid}\n\n/* SITE */\n{_home(objSite)}\nLast update: {datetime.now(UTC):%Y/%m/%d}\n"


def _ads(objSite: WebsiteSettings, strSaid: str) -> str:
    """Who may sell ads, the way https://iabtechlab.com/ads-txt wants it. The services that are there already stay."""
    pthFile = Path(objSite.strFolder) / ADS
    lstLines = pthFile.read_text("utf-8", "replace").splitlines() if pthFile.is_file() else []
    return "\n".join(lstLines if strSaid in lstLines else [*lstLines, strSaid]) + "\n"


_MAKERS: dict[str, Callable[[WebsiteSettings, str], str]] = {
    ROBOTS: _robots,
    SITEMAP: _sitemap,
    LLMS: _llms,
    SECURITY: _security,
    LOST: _lost,
    MANIFEST: _manifest,
    HUMANS: _humans,
    ADS: _ads,
}


def wrong(objFile: RootFile, strSaid: str) -> str:
    """What is wrong with an answer, or nothing."""
    if "\n" in strSaid or "\r" in strSaid:
        return "Only one line fits here."
    if objFile.strAsks == "about" and len(strSaid) < 10:
        return "Say it in a sentence."
    if objFile.strAsks == "contact" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+|(https://|mailto:|tel:)\S+", strSaid):
        return "Type in an email address, or the address of a page."
    if objFile.strAsks == "people" and not strSaid:
        return "Type in at least one name."
    if objFile.strAsks == "ads" and not re.fullmatch(
        r"[\w.-]+\.\w+\s*,\s*[^,]+,\s*(DIRECT|RESELLER)\s*(,\s*\w+)?", strSaid, re.IGNORECASE
    ):
        return "Copy the whole line from your ad service."
    return ""


def make(objSite: WebsiteSettings, objFile: RootFile, strSaid: str = "") -> Path:
    """Writes a good first version. One that is there is kept beside it, unless it is the same."""
    return _write(file(objSite, objFile), _MAKERS[objFile.strFile](objSite, strSaid.strip()).encode())


def put_pictures(objSite: WebsiteSettings, dicPngs: dict[int, bytes]) -> None:
    """Writes the pictures for tabs and phones. Each comes as a PNG of its size, listed in ``PICTURES``."""
    for intSize, strFile in PICTURES.items():
        bytPicture = dicPngs[intSize]
        if strFile == ICON:
            # The old format takes a PNG when a list with one entry stands in front of it.
            bytPicture = struct.pack("<3H4B2H2I", 0, 1, 1, intSize, intSize, 0, 0, 1, 32, len(bytPicture), 22) + bytPicture
        _write(Path(objSite.strFolder) / strFile, bytPicture)


def _write(pthFile: Path, bytNew: bytes) -> Path:
    """Writes a file, and keeps another one that was there beside it."""
    if pthFile.is_file() and pthFile.read_bytes() != bytNew:
        # The web servers never give out a file with this ending.
        pthFile.replace(pthFile.with_name(f"{pthFile.name}.old"))
    pthFile.parent.mkdir(parents=True, exist_ok=True)
    pthFile.write_bytes(bytNew)
    return pthFile
