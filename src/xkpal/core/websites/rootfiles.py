"""The files that search engines, AI services and others look for at every website, and good first versions of them.

What robots.txt says is a request. Most services follow it, and nobody can make the others do so.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..settings import WebsiteSettings
from .rights import walk

ROBOTS, LLMS, SECURITY, SITEMAP, LOST = "robots.txt", "llms.txt", ".well-known/security.txt", "sitemap.xml", "404.html"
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


_MAKERS: dict[str, Callable[[WebsiteSettings, str], str]] = {
    ROBOTS: _robots,
    SITEMAP: _sitemap,
    LLMS: _llms,
    SECURITY: _security,
    LOST: _lost,
}


def wrong(objFile: RootFile, strSaid: str) -> str:
    """What is wrong with an answer, or nothing."""
    if "\n" in strSaid or "\r" in strSaid:
        return "Only one line fits here."
    if objFile.strAsks == "about" and len(strSaid) < 10:
        return "Say it in a sentence."
    if objFile.strAsks == "contact" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+|(https://|mailto:|tel:)\S+", strSaid):
        return "Type in an email address, or the address of a page."
    return ""


def make(objSite: WebsiteSettings, objFile: RootFile, strSaid: str = "") -> Path:
    """Writes a good first version. One that is there is kept beside it, unless it is the same."""
    pthFile = file(objSite, objFile)
    strText = _MAKERS[objFile.strFile](objSite, strSaid.strip())
    if pthFile.is_file() and pthFile.read_text("utf-8", "replace") != strText:
        # The web servers never give out a file with this ending.
        pthFile.replace(pthFile.with_name(f"{pthFile.name}.old"))
    pthFile.parent.mkdir(parents=True, exist_ok=True)
    pthFile.write_text(strText, "utf-8", newline="\n")
    return pthFile
