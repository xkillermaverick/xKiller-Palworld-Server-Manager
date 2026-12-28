"""The door for the owner's shop. Nobody signs in here: every message is signed instead, and nothing else gets through."""

from __future__ import annotations

import asyncio
import json
import time
from typing import TYPE_CHECKING, Any

from aiohttp import web

from ..business.shop import Heard, Shop
from ..business.shops import KINDS, secret_name
from ..business.signed import Checker, NotSigned
from .answering import said

if TYPE_CHECKING:
    from .server import Server

PLACE = "/shop/"
_BODY_WAIT = 20.0


class ShopDoor:
    """Takes the messages of shops, and lets a buyer in who comes back from the checkout."""

    def __init__(self, objServer: Server) -> None:
        """No shop has said anything yet."""
        self._objServer, self._objHost = objServer, objServer.objHost
        self._objChecker, self._lckOrder = Checker(), asyncio.Lock()

    def add_routes(self, objRouter: web.UrlDispatcher) -> None:
        """What can be asked for here."""
        objRouter.add_post(PLACE + "{kind}", self._message)
        objRouter.add_post("/api/claim", self._claim)

    async def _message(self, objRequest: web.Request) -> web.Response:
        """One message. A shop that is off does not exist for whoever asks."""
        objKind, objBook = KINDS.get(objRequest.match_info["kind"]), self._objHost.objCustomers
        if objKind is None or objBook is None or objKind.strId not in objBook.rules().lstShops:
            raise web.HTTPNotFound
        bytBody = await asyncio.wait_for(objRequest.read(), _BODY_WAIT)
        strSecret = self._objHost.objEngine.objSecrets.get(secret_name(objKind.strId))
        try:
            self._objChecker.check(
                strSecret, objRequest.headers.get(objKind.strHeader, ""), bytBody, blnOnce=objKind.blnOnce
            )
        except NotSigned as excError:
            # Only the owner learns why. A stranger with no key should not learn anything.
            self._objHost.dicHeard[objKind.strId] = Heard(time.time(), str(excError))
            return said(403, "The signature is not right.")
        try:
            dicSaid = json.loads(bytBody)
        except (ValueError, RecursionError):
            dicSaid = None
        if not isinstance(dicSaid, dict):
            return said(400, "That was not understood.")
        strSite = f"{'https' if self._objServer.safe(objRequest) else 'http'}://{objRequest.host}"
        # One after the other, so that two messages about the same order cannot make two customers.
        async with self._lckOrder:
            try:
                dicAnswer = await asyncio.to_thread(objKind.fncDo, Shop(self._objHost), dicSaid, strSite)
            except Exception as excError:
                self._objHost.dicHeard[objKind.strId] = Heard(time.time(), str(excError))
                raise
        self._objHost.dicHeard[objKind.strId] = Heard(time.time())
        return web.json_response(dicAnswer)

    async def _claim(self, objRequest: web.Request) -> web.Response:
        """A buyer comes back from the checkout. The shop's own message can still be on its way."""
        strProof = str((await self._objServer.asked(objRequest)).get("order", ""))[:300]
        dicAnswer: dict[str, Any] = {"wait": True}
        if self._objHost.objCustomers is not None:
            async with self._lckOrder:
                tupFound = await asyncio.to_thread(Shop(self._objHost).claim, strProof)
            if tupFound is not None:
                dicAnswer = {"name": tupFound[0].strName, "invite": tupFound[1]}
        return web.json_response(dicAnswer)
