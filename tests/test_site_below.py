"""The site below a path of another web server, such as example.com/palworld."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest
from aiohttp import web

from conftest import Bench, until
from test_site_server import Open
from xkpal.core.site import below


@pytest.fixture
def opened(bench: Bench, tmp_path: Path) -> Open:
    """An open control panel."""
    return Open(bench, tmp_path)


def test_every_address_is_known(opened: Open) -> None:
    """A new address that nobody put into the list would lead to the other web server."""
    objApp = web.Application()
    opened.server._add_routes(objApp)
    assert {objOne.canonical.split("/")[1] for objOne in objApp.router.resources()} - {""} == set(below.OURS)


@pytest.mark.parametrize(
    "strSaid", ["/", "", "palworld", "//evil.example", "/a/../b", "/a b", '/a"b', "/a/b/c/d/e", "/..", "/ä"]
)
def test_only_a_plain_path_counts(strSaid: str) -> None:
    """It ends up in every page, so nothing else may get in."""
    assert below.path(strSaid) == ""
    assert below.path("/palworld/") == "/palworld" and below.path("/a/b.c") == "/a/b.c"


def test_addresses_get_the_path_and_nothing_else_does() -> None:
    """In code, looks, pages and answers, packed or not."""
    strCode = (
        'import "/site/dom.js"; get(`/api/state?x`); a.split("/"); "/sitemap"; url("/icons/a.svg"); "/control"; "C:/site/x"'
    )
    strWanted = (
        'import "/p/site/dom.js"; get(`/p/api/state?x`); a.split("/"); "/sitemap"; url("/p/icons/a.svg"); "/p/control"; '
        '"C:/site/x"'
    )
    for blnPacked in (False, True):
        bytBody = gzip.compress(strCode.encode()) if blnPacked else strCode.encode()
        dicHeaders = {"Content-Encoding": "gzip"} if blnPacked else {}
        objAnswer = web.Response(body=bytBody, content_type="text/javascript", headers=dicHeaders)
        below.give_back(objAnswer, "/p")
        assert objAnswer.body == strWanted.encode() and "Content-Encoding" not in objAnswer.headers
    objPicture = web.Response(body=b'"/site/', content_type="image/png", headers={"Location": "/control"})
    below.give_back(objPicture, "/p")
    assert objPicture.body == b'"/site/' and objPicture.headers["Location"] == "/p/control"
    dicSent = {"a": "/p/page/join", "b": "/p/", "c": "/p/other", "d": "/pa/page/x"}
    dicKept = json.loads(below.take_away(json.dumps(dicSent).encode(), "/p"))
    assert dicKept == {"a": "/page/join", "b": "/", "c": "/p/other", "d": "/pa/page/x"}


def test_only_a_trusted_web_server_is_believed(opened: Open) -> None:
    """Otherwise a visitor could make the site give out false addresses. A design is kept without the path."""
    objBrowser = opened.browser("owner")
    dicPassed = {below.HEADER: "/palworld", "X-Forwarded-For": "203.0.113.9"}
    assert b'"/site/site.css"' in objBrowser.ask("GET", "/control")[1]
    objBrowser.dicHeaders = {below.HEADER: "/palworld"}
    assert b'"/site/site.css"' in objBrowser.ask("GET", "/control")[1]
    opened.objEngine.settings.objSite.lstProxies = ["127.0.0.1"]
    opened.objEngine.settings.objSite.strReach = "everywhere"
    opened.objEngine.objFeatures.sync()
    until(lambda: opened.server.open and opened.server.intPort)
    objBrowser = opened.browser()
    objBrowser.dicHeaders = dicPassed
    assert objBrowser.sign_in("The owner")[0] == 200
    for strPath, bytWanted in (
        ("/control", b'"/palworld/site/site.css"'),
        ("/site/link.js", b'"/palworld/site/'),
        ("/site.webmanifest", b'"/palworld/control"'),
    ):
        bytSaid = objBrowser.whole("GET", strPath).read()
        assert bytWanted in bytSaid and b'"/site/' not in bytSaid, strPath
    assert objBrowser.ask("GET", "/api/me")[1]["name"] == "The owner"
