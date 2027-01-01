"""Files that arrive from a browser. Nothing can use one before all of it is there and was scanned."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import secrets
import shutil
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aiohttp import web

from ..download import Arrival, HeldBack
from ..files import PRIVATE
from ..modstore import archive
from ..tasks import Task
from .answers import Route, design, files, linked, modfind, text_of, world
from .folder import check_room
from .host import Caller
from .people import SiteError

if TYPE_CHECKING:
    from .server import Server

CHUNK = 1024 * 1024
MOST_FILM = 1024**3
MOST_WORLD = 64 * 1024**3
MOD, FILE, MEDIA, WEBSITE, BACKUP = "mod", "file", "media", "website", "backup"
# What each kind of upload is for: the right it takes, and the page it belongs to.
NEEDS = {
    MOD: ("mods", "mods"),
    FILE: ("files_add", "files"),
    MEDIA: ("design", "website"),
    WEBSITE: ("design", "website"),
    BACKUP: ("world", "backups"),
}


class Uploads:
    """Takes in files for the open folder, and mods."""

    def __init__(self, objServer: Server) -> None:
        """Nothing is on its way yet."""
        self._objServer, self._objHost, self._objEngine = objServer, objServer.objHost, objServer.objEngine

    def add_routes(self, objRouter: web.UrlDispatcher) -> None:
        """What can be sent here."""
        objRouter.add_put("/api/files/upload", functools.partial(self._upload, strKind=FILE))
        objRouter.add_put("/api/mods/upload", functools.partial(self._upload, strKind=MOD))
        objRouter.add_put("/api/backups/upload", functools.partial(self._upload, strKind=BACKUP))
        objRouter.add_put("/api/design/upload", functools.partial(self._upload, strKind=MEDIA))
        objRouter.add_put("/api/design/unpack", functools.partial(self._upload, strKind=WEBSITE))

    async def _upload(self, objRequest: web.Request, strKind: str) -> web.Response:
        """Takes a file in piece by piece. Nothing can use it until all of it arrived and was looked at."""
        objRoute = Route("PUT", "", lambda *_: None, *NEEDS[strKind])
        objCaller = self._objServer.allowed(await self._objServer.caller(objRequest), objRoute)
        dicAsked, intSize = await self._objServer.asked(objRequest), objRequest.content_length or 0
        if objRequest.content_length is None:
            raise SiteError("The browser did not say how large the file is.")
        strName = Path(str(dicAsked.get("name", ""))).name[:200]
        pthTarget: Path | None = None
        if strKind == MOD:
            if Path(strName).suffix.lower() not in archive.ENDINGS or intSize > 4 * 1024**3:
                raise SiteError("A mod is a .zip, .7z, .rar or .pak file of at most 4 GB.")
        elif strKind == BACKUP:
            world.may_bring(self._objHost, strName)
            if intSize > MOST_WORLD:
                raise SiteError("That is too large for a backup.")
        elif strKind != FILE:
            if intSize > MOST_FILM:
                raise SiteError("A file for the website can be 1 GB at most.")
        else:
            pthTarget = await asyncio.to_thread(files.begin_upload, self._objHost, objCaller, dicAsked, intSize)
        pthPart = self._objHost.pthArriving / f"{uuid.uuid4().hex}{Path(strName).suffix.lower()[:10]}"
        objTask = Task(strName)
        objMeter = self._objEngine.objTransfers.watch(
            strName, "the control panel", objTask, blnUp=True, strBy=objCaller.objPerson.strName
        )
        excProblem: BaseException | None = None
        try:
            await self._receive(objRequest, pthPart, intSize, objMeter, objTask)
            # A large file takes a while. Whoever was suspended in the meantime no longer adds anything.
            objCaller = self._objServer.allowed(await self._objServer.caller(objRequest), objRoute)
            objMeter.checking()
            dicSaid = await asyncio.to_thread(self._arrived, objCaller, dicAsked, pthPart, strName, pthTarget, strKind)
            return web.json_response(dicSaid)
        except HeldBack as excError:
            excProblem = excError
            raise SiteError(str(excError)) from excError
        except BaseException as excError:
            excProblem = excError
            raise
        finally:
            self._objEngine.objTransfers.end(objMeter, excProblem)
            with contextlib.suppress(OSError):
                pthPart.unlink(missing_ok=True)

    @staticmethod
    async def _receive(objRequest: web.Request, pthPart: Path, intSize: int, objMeter: Any, objTask: Task) -> None:
        """Writes the bytes down as they come."""
        await asyncio.to_thread(pthPart.parent.mkdir, PRIVATE, True, True)
        await asyncio.to_thread(check_room, pthPart.parent, intSize)
        objMeter.begin(0, intSize)
        intSeen = 0
        with await asyncio.to_thread(pthPart.open, "xb") as filPart:
            while True:
                bytPiece = await asyncio.wait_for(objRequest.content.read(CHUNK), 120)
                if not bytPiece:
                    break
                intSeen += len(bytPiece)
                if intSeen > intSize:
                    raise SiteError("More arrived than the browser said.")

                def keep(bytPiece: bytes = bytPiece) -> None:
                    """Writes one piece, as fast as the limit for transfers lets it."""
                    objTask.check()
                    objMeter.objGo.wait(600)
                    # Asked again for each piece, because several files can arrive at once.
                    check_room(pthPart.parent, len(bytPiece))
                    filPart.write(bytPiece)
                    objMeter.moved(len(bytPiece))

                await asyncio.to_thread(keep)
        if intSeen != intSize:
            raise SiteError("The upload was cut off. Try it again.")

    def _arrived(
        self,
        objCaller: Caller,
        dicAsked: dict[str, Any],
        pthPart: Path,
        strName: str,
        pthTarget: Path | None,
        strKind: str,
    ) -> dict[str, Any]:
        """Has the file looked at, and puts it where it belongs."""
        strFrom = objCaller.objPerson.strName
        self._objEngine.objTransfers.inspect(
            Arrival(pthPart, strName, strFrom, str(pthTarget) if pthTarget else "", "", strFrom)
        )
        if strKind == BACKUP:
            return world.take_backup(self._objHost, objCaller, pthPart, strName)
        if strKind in (MEDIA, WEBSITE):
            return design.end_upload(self._objHost, objCaller, pthPart, strName, blnSite=strKind == WEBSITE)
        if pthTarget is not None:
            return files.end_upload(self._objHost, objCaller, dicAsked, pthPart)
        # The name of a .pak file is the name of the mod, so it gets its own back in a folder of its own.
        pthFolder = pthPart.with_name(f"{secrets.token_hex(8)}-mod")
        pthNamed = pthFolder / Path(strName).name
        pthFolder.mkdir()
        if text_of(dicAsked, "id", 200):
            return self._for_a_page(objCaller, dicAsked, pthPart, pthNamed)
        try:
            pthPart.rename(pthNamed)
            objFrom = linked.origin(objCaller, dicAsked, pthNamed.stem)
            strReplaces = text_of(dicAsked, "replaces", 20) if objCaller.linked else ""
            return world.take_mod(self._objHost, objCaller, pthNamed, objFrom, strReplaces)
        finally:
            pthNamed.unlink(missing_ok=True)
            pthFolder.rmdir()

    def _for_a_page(self, objCaller: Caller, dicAsked: dict[str, Any], pthPart: Path, pthNamed: Path) -> dict[str, Any]:
        """Hands over a file for the mod whose page is open. The job deletes it, and here it is only deleted without one."""
        try:
            pthPart.rename(pthNamed)
            return modfind.bring(self._objHost, objCaller, dicAsked, pthNamed)
        except BaseException:
            shutil.rmtree(pthNamed.parent, ignore_errors=True)
            raise
