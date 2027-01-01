"""The site below a path of another web server, such as example.com/palworld.

That web server takes the path away before it asks here, and says so in a header. Every address the site gives out about
itself gets the path back on the way out, in one place, so that no page has to know about it.
"""

from __future__ import annotations

import gzip
import re

from aiohttp import web

HEADER = "X-Forwarded-Prefix"
_rgxPath = re.compile(r"(?:/(?!\.+(?:/|$))[\w.~-]{1,60}){1,4}", re.ASCII)
# The first part of every address of this site. tests/test_site_below.py compares it with the addresses there are.
OURS = (
    *("api", "at", "control", "greeting", "icons", "images", "languages", "media", "metrics", "page", "picture", "plug-ins"),
    *("robots.txt", "shop", "site", "site.webmanifest", "sitemap.xml", "style.css", "theme.css"),
)
_rgxOurs = re.compile(rb"([\"'`(])(/(?:" + "|".join(map(re.escape, OURS)).encode() + rb")(?=[/\"'`?#)]))")
_TEXTS = ("text/html", "text/css", "text/javascript", "application/json", "application/manifest+json")


def path(strSaid: str) -> str:
    """The path, when it is one. Anything else counts as none."""
    strPath = strSaid.strip().rstrip("/")
    return strPath if _rgxPath.fullmatch(strPath) else ""


def give_back(objAnswer: web.StreamResponse, strPath: str) -> None:
    """Puts the path in front of every address of the site in an answer."""
    if objAnswer.headers.get("Location", "").startswith("/"):
        objAnswer.headers["Location"] = strPath + objAnswer.headers["Location"]
    if (
        not isinstance(objAnswer, web.Response)
        or objAnswer.content_type not in _TEXTS
        or not isinstance(objAnswer.body, bytes)
    ):
        return
    bytBody = objAnswer.body
    if objAnswer.headers.get("Content-Encoding") == "gzip":
        bytBody = gzip.decompress(bytBody)
        del objAnswer.headers["Content-Encoding"]
    objAnswer.body = _rgxOurs.sub(rb"\1" + strPath.encode() + rb"\2", bytBody)


def take_away(bytAsked: bytes, strPath: str) -> bytes:
    """Takes the path out of what a page sends, so that a design works without this web server as well."""
    return re.sub(rb'"' + re.escape(strPath).encode() + rb'(?=/(?:page|media)/|/")', b'"', bytAsked)
