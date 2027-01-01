"""The website that visitors see. The control panel stands beside it, at /control.

Every page is written here with its title, its loading screen and its content, so it is there at once, and search engines
and link previews can read it. The browser draws the elements from that content and asks for new live values now and then.
"""

from __future__ import annotations

import asyncio
import html
import json
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from aiohttp import web

from .. import brand
from ..paths import asset
from ..reminder import WORDS
from .answering import answered
from .design import kept, looks, seen
from .design.seen import Guest
from .design.values import Values
from .people import SiteError

if TYPE_CHECKING:
    from .server import Server

LIVE = "/api/website/live"
FOREVER = "public, max-age=31536000, immutable"  # An uploaded file keeps its name, and another one gets another name.
# The same as everywhere on this site, and the other websites somebody put on this page.
RULES = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self'; font-src 'self'; "
    "connect-src 'self'; frame-src {}; manifest-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'; "
    "require-trusted-types-for 'script'; trusted-types 'none'"
)
_GAP = re.compile(r"\{\{(\w+)\}\}")


def filled(strTemplate: str, dicParts: dict[str, str]) -> str:
    """Puts the parts into a template in one go, so nothing inside a part is ever taken for a gap."""
    return _GAP.sub(lambda mchGap: dicParts[mchGap[1]], strTemplate)


def loader(dicLoader: dict[str, Any], strLogo: str, strClan: str = "") -> str:
    """The loading screen. It stands in the page itself, so it is the first thing that shows.

    ``strClan`` is what it says without a commercial license, with the logo that belongs to it.
    """
    if dicLoader["kind"] == "none":
        return ""
    if strClan:
        dicLoader, strLogo = {**dicLoader, "logo": True, "text": strClan}, "/images/loading.png"
    strPicture = f'<img src="{html.escape(strLogo)}" alt="" width="64" height="64">' if dicLoader["logo"] else ""
    strText = f"<p>{html.escape(dicLoader['text'])}</p>" if dicLoader["text"] else ""
    return (
        f'<div class="loader" id="loader" data-kind="{dicLoader["kind"]}" role="status" aria-label="Loading">'
        f'<div class="turn"><i></i><i></i><i></i>{strPicture}</div>{strText}</div>'
    )


class Home:
    """Everything that belongs to the website for visitors."""

    def __init__(self, objServer: Server) -> None:
        """Reads the templates once."""
        self._objServer, self._objHost, self._objEngine = objServer, objServer.objHost, objServer.objEngine
        self.objValues = self._objHost.objValues = Values(self._objEngine)
        self._strTemplate = (asset("site") / "home" / "home.html").read_text("utf-8")

    def add_routes(self, objRouter: web.UrlDispatcher) -> None:
        """What visitors can load."""
        objRouter.add_get("/", self._page)
        objRouter.add_get("/page/{slug}", self._page)
        objRouter.add_get("/style.css", self._style)
        objRouter.add_get("/media/{name}", self._media)
        objRouter.add_get(LIVE, self._live)
        objRouter.add_get("/robots.txt", self._robots)
        objRouter.add_get("/sitemap.xml", self._sitemap)

    @property
    def on(self) -> bool:
        """Says if there is a website. Without one, the control panel is all there is."""
        return self._objHost.options.blnWebsite

    async def _guest(self, objRequest: web.Request) -> Guest:
        """Whoever looks at a page."""
        objCaller = await self._objServer.caller(objRequest)
        if objCaller is None or objCaller.linked:
            return Guest(blnLinked=objCaller is not None)
        return Guest(objCaller.objMember.strName, objCaller.objMember.strRole, objCaller.objPerson.may("design"))

    def _asked(self, objRequest: web.Request) -> tuple[dict[str, Any], str]:
        """The website, and which of its pages is meant."""
        if not self.on:
            raise web.HTTPNotFound
        strSlug = objRequest.match_info.get("slug", objRequest.query.get("page", ""))[:80]
        return self._objHost.objDesign.live, strSlug

    # The page

    async def _page(self, objRequest: web.Request) -> web.StreamResponse:
        """One page of the website. When it is off, the control panel opens instead."""
        objGuest = await self._guest(objRequest)
        # A linked manager opens this address to look after the server, not to read the website.
        if objRequest.path == "/" and (not self.on or objGuest.blnLinked):
            return self._objServer.objPages.control(objRequest)
        dicLive, strSlug = self._asked(objRequest)
        return await asyncio.to_thread(self._written, objRequest, dicLive, strSlug, objGuest)

    def _written(self, objRequest: web.Request, dicLive: dict[str, Any], strSlug: str, objGuest: Guest) -> web.Response:
        """Writes the page for one guest."""
        dicDesign = dicLive["design"]
        dicShown = seen.shown(dicDesign, strSlug, objGuest)
        dicPage = dicShown["page"]
        blnThere = any(dicOne["slug"] == strSlug for dicOne in dicDesign["pages"])
        strName = dicDesign["top"]["name"] or self._objHost.title
        strLogo = self._address_of(dicDesign["top"]["logo"])
        dicShown |= {
            "name": strName,
            "logo": strLogo,
            "stamp": dicLive["stamp"],
            **self._objHost.scenery(),
            "locked": blnThere and dicPage is None,
            "values": self.objValues.of_page(dicPage) if dicPage else {},
            "reminder": WORDS if self._objEngine.objReminder.public else "",
        }
        strTitle = strName if not strSlug or dicPage is None else f"{dicPage['title']}, {strName}"
        strAbout = (dicPage or {}).get("about", "") or self._objHost.options.strWelcome or strName
        strTab = self._address_of(dicDesign["top"]["tab"] or dicDesign["top"]["logo"])
        strPicture = self._preview(dicPage)
        strHere = f"{'https' if self._objServer.safe(objRequest) else 'http'}://{objRequest.host}"
        strText = filled(
            self._strTemplate,
            {
                "title": html.escape(strTitle),
                "about": html.escape(strAbout[:300]),
                "tab": html.escape(strTab),
                "picture": html.escape(strHere + (strPicture or strLogo)),
                "here": html.escape(strHere + objRequest.path),
                "stamp": dicLive["stamp"],
                "motion": "" if dicDesign["look"]["motion"] else " data-still",
                "loader": loader(dicDesign["loader"], strLogo, "" if brand.works(self._objEngine) else brand.CLAN),
                # Nothing inside can end the block that holds it.
                "content": json.dumps(dicShown, ensure_ascii=False).replace("<", "\\u003c"),
            },
        )
        intStatus = 200 if dicPage else 403 if blnThere else 404
        objAnswer = web.Response(text=strText, status=intStatus, content_type="text/html", charset="utf-8")
        # The control panel shows a small preview of it.
        objAnswer.headers["X-Frame-Options"] = "SAMEORIGIN"
        objAnswer.headers["Content-Security-Policy"] = RULES.format(" ".join(seen.embeds(dicPage)) or "'none'")
        objAnswer.headers["Cache-Control"] = "no-cache"
        if dicDesign["found"] and dicPage and dicPage["who"] == "all":
            objAnswer.headers["X-Robots-Tag"] = "all"
        objAnswer.enable_compression()
        return objAnswer

    def _address_of(self, strMedia: str) -> str:
        """Where a picture of the website is. Without one of its own it is the mark of the app."""
        return f"/media/{strMedia}" if strMedia else "/images/mark.png"

    @staticmethod
    def _preview(dicPage: dict[str, Any] | None) -> str:
        """The first picture on a page, for whoever shares a link to it."""
        for dicBlock in dicPage["blocks"] if dicPage else []:
            if strPicture := dicBlock["with"].get("picture"):
                return f"/media/{strPicture}"
        return ""

    # What belongs to it

    async def _style(self, _objRequest: web.Request) -> web.Response:
        """The look of the website, with the owner's own rules at the end."""
        if not self.on:
            raise web.HTTPNotFound
        objAnswer = web.Response(text=await asyncio.to_thread(self._sheet), content_type="text/css", charset="utf-8")
        objAnswer.headers["Cache-Control"] = "no-cache"
        objAnswer.enable_compression()
        return objAnswer

    def _sheet(self) -> str:
        """Writes the style sheet."""
        dicDesign = self._objHost.objDesign.live["design"]
        return looks.sheet(dicDesign["look"], self._objHost.colors(dicDesign["look"])) + dicDesign["style"]

    async def _media(self, objRequest: web.Request) -> web.StreamResponse:
        """An uploaded file. Pictures and videos are shown, and everything else is only ever saved."""
        try:
            pthFile, strType, strName = await asyncio.to_thread(self._objHost.objDesign.media, objRequest.match_info["name"])
        except SiteError as excError:
            raise web.HTTPNotFound from excError
        objAnswer = web.FileResponse(pthFile)
        objAnswer.headers["Content-Type"] = strType
        objAnswer.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
        objAnswer.headers["Cache-Control"] = FOREVER
        if strType == kept.SAVED:
            objAnswer.headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(strName, safe='')}"
        return objAnswer

    async def _live(self, objRequest: web.Request) -> web.Response:
        """The newest values for one page, and the stamp that says if the page itself is still the newest."""
        dicLive, strSlug = self._asked(objRequest)
        dicPage = seen.page_of(dicLive["design"], strSlug, await self._guest(objRequest))
        dicValues = await asyncio.to_thread(self.objValues.of_page, dicPage) if dicPage else {}
        return answered({"stamp": dicLive["stamp"], "values": dicValues})

    async def _robots(self, objRequest: web.Request) -> web.Response:
        """Search engines find the website only when its owner wants that, and never the control panel."""
        if not self.on or not self._objHost.objDesign.live["design"]["found"]:
            return web.Response(text="User-agent: *\nDisallow: /\n")
        strHere = f"{'https' if self._objServer.safe(objRequest) else 'http'}://{objRequest.host}"
        return web.Response(text=f"User-agent: *\nDisallow: /control\nDisallow: /api/\nSitemap: {strHere}/sitemap.xml\n")

    async def _sitemap(self, objRequest: web.Request) -> web.Response:
        """The pages for search engines, when they may find them."""
        dicDesign = self._asked(objRequest)[0]["design"]
        if not dicDesign["found"]:
            raise web.HTTPNotFound
        strHere = f"{'https' if self._objServer.safe(objRequest) else 'http'}://{html.escape(objRequest.host)}"
        lstPlaces = [
            f"<url><loc>{strHere}/{'page/' * bool(dicOne['slug'])}{dicOne['slug']}</loc></url>"
            for dicOne in dicDesign["pages"]
            if dicOne["who"] == "all"
        ]
        strText = f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{"".join(lstPlaces)}</urlset>\n'
        return web.Response(text=strText, content_type="application/xml", charset="utf-8")
