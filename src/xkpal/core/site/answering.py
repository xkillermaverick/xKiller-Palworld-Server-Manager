"""The few things that every part of the site needs to answer a browser."""

from __future__ import annotations

from typing import Any

from aiohttp import web

from .shield import Address

ADDRESS: web.RequestKey[Address] = web.RequestKey("address", object)  # Where a visitor really comes from.
WORTH_PACKING = 2048  # Bytes. Anything shorter travels just as fast as it is.


def said(intStatus: int, strWords: str, **dicMore: Any) -> web.Response:
    """An answer that is an apology."""
    return web.json_response({"problem": strWords, **dicMore}, status=intStatus)


def answered(varResult: Any) -> web.Response:
    """An answer in JSON, packed when it is long."""
    objAnswer = web.json_response(varResult)
    if len(objAnswer.body or b"") > WORTH_PACKING:  # type: ignore[arg-type]
        objAnswer.enable_compression()
    return objAnswer
