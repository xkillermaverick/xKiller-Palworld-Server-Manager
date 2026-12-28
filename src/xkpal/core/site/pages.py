"""The files a browser loads: the page itself, its colors, its words, pictures, and plug-ins in their closed frame."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

from aiohttp import web

from .. import greetings, language
from ..paths import asset
from .people import SiteError
from .plugins import TYPES

if TYPE_CHECKING:
    from .server import Server

FOLDERS = ("pages", "home", "maker", "sky")  # The parts of the site that have a folder of their own.
PACKED = frozenset([".html", ".js", ".css", ".svg"])  # Text gets much shorter on the way. Pictures and fonts already are.
# A plug-in runs in a closed frame with no access to the rest, and cannot send anything anywhere.
PLUGIN_RULES = (
    "sandbox allow-scripts; default-src 'none'; script-src {0}; style-src {0} 'unsafe-inline'; img-src {0} data:; "
    "font-src {0}; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"
)


class Pages:
    """Everything that is shown and holds no secret, so nobody has to be signed in for it."""

    def __init__(self, objServer: Server) -> None:
        """Remembers where the files of the page are."""
        self._objHost, self._objEngine = objServer.objHost, objServer.objEngine
        self._pthPages = asset("site")

    def add_routes(self, objRouter: web.UrlDispatcher) -> None:
        """What can be loaded."""
        objRouter.add_get("/control", self._control)
        objRouter.add_get("/control/maker", self._maker)
        objRouter.add_get("/site/{name}", self._asset)
        for strFolder in FOLDERS:
            objRouter.add_get(f"/site/{strFolder}/{{name}}", self._asset)
        objRouter.add_get("/theme.css", self._theme)
        objRouter.add_get("/icons/{name}", self._shared)
        objRouter.add_get("/images/{name}", self._shared)
        objRouter.add_get("/languages/{name}", self._words)
        objRouter.add_get("/picture", self._picture)
        objRouter.add_get("/greeting/{name}", self._greeting)
        objRouter.add_get("/site.webmanifest", self._manifest)
        objRouter.add_get("/plug-ins/{id}/{place:.+}", self._plugin)

    def _file(self, pthFolder: Path, strName: str, *, blnKeep: bool) -> web.StreamResponse:
        """One of the app's own files."""
        pthFile = pthFolder / strName
        strType = TYPES.get(pthFile.suffix)
        if strName != Path(strName).name or strType is None or not pthFile.is_file():
            raise web.HTTPNotFound
        objAnswer = web.FileResponse(pthFile)
        objAnswer.headers["Content-Type"] = strType + ("; charset=utf-8" if strType.startswith("text/") else "")
        # Pages are asked for each time, so an update of the app counts at once.
        objAnswer.headers["Cache-Control"] = "public, max-age=604800" if blnKeep else "no-cache"
        if pthFile.suffix in PACKED:
            objAnswer.enable_compression()
        return objAnswer

    def control(self) -> web.StreamResponse:
        """The control panel is one page. Everything else happens inside it."""
        return self._file(self._pthPages, "index.html", blnKeep=False)

    async def _control(self, _objRequest: web.Request) -> web.StreamResponse:
        """The control panel at its own address."""
        return self.control()

    async def _maker(self, _objRequest: web.Request) -> web.StreamResponse:
        """The page maker, which needs the whole window. It asks for everything it shows, so it holds no secret."""
        return self._file(self._pthPages / "maker", "maker.html", blnKeep=False)

    async def _asset(self, objRequest: web.Request) -> web.StreamResponse:
        """The code, the looks and the fonts of the page."""
        strFolder, strName = objRequest.path.split("/")[2], objRequest.match_info["name"]
        pthFolder = self._pthPages / strFolder if strFolder in FOLDERS else self._pthPages
        return self._file(pthFolder, strName, blnKeep=strName.endswith(".woff2"))

    async def _theme(self, _objRequest: web.Request) -> web.Response:
        """The colors and shapes of the page. They hold nothing but colors, numbers and our own words, whatever a theme file says."""
        strSheet = await asyncio.to_thread(self._objHost.style_sheet)
        objAnswer = web.Response(text=strSheet, content_type="text/css", charset="utf-8")
        objAnswer.headers["Cache-Control"] = "no-cache"
        return objAnswer

    async def _shared(self, objRequest: web.Request) -> web.StreamResponse:
        """Icons and pictures, which the app itself uses too."""
        return self._file(asset(objRequest.path.split("/")[1]), objRequest.match_info["name"], blnKeep=True)

    async def _words(self, objRequest: web.Request) -> web.StreamResponse:
        """The words of one language. What somebody on this computer put right by hand counts first."""
        strCode = objRequest.match_info["name"].removesuffix(".json")
        if strCode not in language.NAMES:
            raise web.HTTPNotFound
        dicTexts = await asyncio.to_thread(language.texts, strCode, self._objEngine.objPaths.languages)
        objAnswer = web.json_response(dicTexts)
        objAnswer.headers["Cache-Control"] = "no-cache"
        objAnswer.enable_compression()
        return objAnswer

    async def _greeting(self, objRequest: web.Request) -> web.StreamResponse:
        """The picture of a message to everybody. It is public on the owner's website too."""
        strName = objRequest.match_info["name"]
        if not greetings.rgxPicture.fullmatch(strName):
            raise web.HTTPNotFound
        pthPicture = greetings.picture(self._objEngine.objPaths.pthRoot, strName)
        return self._file(pthPicture.parent, pthPicture.name, blnKeep=True)

    async def _picture(self, _objRequest: web.Request) -> web.StreamResponse:
        """The picture the user chose for the site."""
        pthPicture = Path(self._objHost.options.strPicture.strip() or "none")
        if pthPicture.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp") or not pthPicture.is_file():
            raise web.HTTPNotFound
        objAnswer = web.FileResponse(pthPicture)
        objAnswer.headers["Content-Type"] = TYPES.get(pthPicture.suffix.lower(), "image/jpeg")
        objAnswer.headers["Cache-Control"] = "no-cache"
        return objAnswer

    async def _manifest(self, _objRequest: web.Request) -> web.Response:
        """Lets a phone keep the site as an app."""
        objLight, objDark, strOnly = await asyncio.to_thread(self._objHost.colors)
        strWindow = (objLight if strOnly == "light" else objDark).window
        dicAbout = {
            "name": self._objHost.title,
            "short_name": self._objHost.title[:12],
            "start_url": "/control",
            "scope": "/",
            "display": "standalone",
            "background_color": strWindow,
            "theme_color": strWindow,
            "icons": [{"src": "/images/mark.png", "sizes": "any", "type": "image/png"}],
        }
        return web.json_response(dicAbout, content_type="application/manifest+json")

    async def _plugin(self, objRequest: web.Request) -> web.StreamResponse:
        """A file of a plug-in, which can only run in its closed frame.

        A closed frame sends no cookie, so its files are open to whoever can reach the site. They hold no secrets.
        """
        strId = objRequest.match_info["id"]
        if f"plugin:{strId}" in self._objHost.options.lstHidden:
            raise web.HTTPNotFound
        try:
            pthFile, strType = await asyncio.to_thread(self._objHost.objPlugins.file, strId, objRequest.match_info["place"])
        except SiteError as excError:
            raise web.HTTPNotFound from excError
        objAnswer = web.FileResponse(pthFile)
        objAnswer.headers["Content-Type"] = strType + ("; charset=utf-8" if strType.startswith("text/") else "")
        strPlace = (
            f"{'https' if self._objHost.options.blnSecure else objRequest.scheme}://{objRequest.host}/plug-ins/{strId}/"
        )
        objAnswer.headers["Content-Security-Policy"] = PLUGIN_RULES.format(strPlace)
        objAnswer.headers["Cache-Control"] = "no-cache"
        # The frame has no address of its own, so its code counts as coming from somewhere else.
        objAnswer.headers["Access-Control-Allow-Origin"] = "*"
        return objAnswer
