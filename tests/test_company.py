"""Signing in with the accounts of a company, with a stand-in for the company."""

from __future__ import annotations

import base64
import hashlib
import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest

from conftest import Bench
from test_site_server import Browser, Open
from xkpal.core.download import DownloadError
from xkpal.core.site import company

ISSUER = "https://login.example.com/clan"


def packed(varWhat: Any) -> str:
    """A part of a token."""
    return base64.urlsafe_b64encode(json.dumps(varWhat).encode()).rstrip(b"=").decode()


class Firm:
    """The company: it knows one person, and answers once for each code."""

    def __init__(self, objOpen: Open, monkeypatch: pytest.MonkeyPatch) -> None:
        """Takes the place of the internet."""
        self.objOpen, self.dicAsked, self.lstSent = objOpen, {}, []
        self.dicWho: dict[str, Any] = {"sub": "77", "name": "Ana Wolf", "email": "ana@example.com", "email_verified": True}
        self.dicAbout: dict[str, Any] = {
            "issuer": ISSUER,
            "authorization_endpoint": f"{ISSUER}/go",
            "token_endpoint": f"{ISSUER}/token",
        }
        monkeypatch.setattr(company.download, "fetch_json", self.about)
        monkeypatch.setattr(company.download, "fetch_bytes", self.token)
        objOptions = objOpen.objEngine.settings.objSite
        objOptions.blnCompanyOn, objOptions.strCompany, objOptions.strCompanyId = True, f"{ISSUER}/", "palworld"
        objOptions.strCompanyName = "Example"
        objOpen.objEngine.objSecrets.set(company.KEPT_AS, "a secret")
        self.objOptions = objOptions

    def about(self, strUrl: str, **_dicMore: Any) -> dict[str, Any]:
        """What the company says about itself."""
        assert strUrl == f"{ISSUER}/.well-known/openid-configuration"
        return self.dicAbout

    def token(self, strUrl: str, *, bytBody: bytes, dicHeaders: dict[str, str], **_dicMore: Any) -> bytes:
        """Changes a code for the person, when everything about the question is right."""
        dicSent = dict(parse_qsl(bytBody.decode()))
        self.lstSent.append(dicSent)
        assert strUrl == f"{ISSUER}/token"
        assert base64.b64decode(dicHeaders["Authorization"].removeprefix("Basic ")) == b"palworld:a%20secret"
        strProof = base64.urlsafe_b64encode(hashlib.sha256(dicSent["code_verifier"].encode()).digest()).rstrip(b"=")
        assert (
            strProof.decode() == self.dicAsked["code_challenge"] and dicSent["redirect_uri"] == self.dicAsked["redirect_uri"]
        )
        dicWho = {"iss": ISSUER, "aud": "palworld", "exp": time.time() + 300, "nonce": self.dicAsked["nonce"]} | self.dicWho
        return json.dumps({"id_token": f"{packed({'alg': 'RS256'})}.{packed(dicWho)}.x"}).encode()

    def go(self, objBrowser: Browser, strPath: str = company.PLACE) -> str:
        """Sends a browser to the company. Gives the address it comes back to."""
        objAnswer = objBrowser.whole("GET", strPath)
        assert objAnswer.status == 303, objAnswer.read()
        strTo = objAnswer.headers["Location"]
        assert strTo.startswith(f"{ISSUER}/go?"), strTo
        self.dicAsked = dict(parse_qsl(urlsplit(strTo).query))
        assert self.dicAsked["client_id"] == "palworld" and "openid" in self.dicAsked["scope"]
        objBack = urlsplit(self.dicAsked["redirect_uri"])
        return f"{objBack.path}?code=abc&state={self.dicAsked['state']}"

    def through(self, objBrowser: Browser, strPath: str = company.PLACE) -> str:
        """There and back. Gives where the browser ends."""
        objAnswer = objBrowser.whole("GET", self.go(objBrowser, strPath))
        assert objAnswer.status == 303
        return objAnswer.headers["Location"]


@pytest.fixture
def firm(bench: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Firm:
    """An open site with a company."""
    return Firm(Open(bench, tmp_path), monkeypatch)


def test_somebody_new_gets_the_role_the_owner_chose(firm: Firm) -> None:
    """Without a choice nobody new comes in. With one, the same person keeps one account."""
    objBrowser = firm.objOpen.browser()
    assert objBrowser.ask("GET", "/api/hello")[1]["company"] == {"name": "Example"}
    assert firm.through(objBrowser) == "/control#company=unknown"
    firm.objOptions.strCompanyRole = "owner"
    assert firm.through(objBrowser) == "/control#company=unknown"
    firm.objOptions.strCompanyRole, firm.objOptions.lstCompanyDomains = "moderator", ["@other.example"]
    assert firm.through(objBrowser) == "/control#company=unknown"
    firm.objOptions.lstCompanyDomains = ["other.example", "Example.com"]
    assert firm.through(objBrowser) == "/control"
    dicMe = objBrowser.ask("GET", "/api/me")[1]
    assert (dicMe["name"], dicMe["role"], dicMe["company"]) == (
        "Ana Wolf",
        "Helper",
        {"name": "Example", "on": True, "only": True},
    )
    firm.dicWho["name"] = "Ana Fox"
    assert firm.through(firm.objOpen.browser()) == "/control"
    lstAll = [objOne.strName for objOne in firm.objOpen.host.objPeople.everyone()]
    assert lstAll.count("Ana Wolf") == 1 and "Ana Fox" not in lstAll
    # Whoever was stopped here stays out, whatever the company says. And without a password the connection cannot end.
    strId = next(objOne.strId for objOne in firm.objOpen.host.objPeople.everyone() if objOne.strName == "Ana Wolf")
    assert objBrowser.ask("POST", "/api/me/company/end", {})[0] == 400
    firm.objOpen.host.objPeople.stop(strId, True)
    assert firm.through(firm.objOpen.browser()) == "/control#company=unknown"


def test_an_account_is_connected_and_never_taken_over(firm: Firm) -> None:
    """The same name alone opens nothing. Only who is signed in can connect the two."""
    firm.dicWho["name"], firm.objOptions.strCompanyRole = "The admin", "viewer"
    assert firm.through(firm.objOpen.browser()) == "/control#company=taken"
    objBrowser = firm.objOpen.browser("admin")
    intStatus, dicSaid = objBrowser.ask("POST", "/api/me/company", {})
    assert intStatus == 200
    assert firm.through(objBrowser, dicSaid["address"]) == "/control"
    # The key works once.
    assert firm.objOpen.browser().whole("GET", dicSaid["address"]).headers["Location"] == "/control#company=failed"
    objOther = firm.objOpen.browser()
    assert firm.through(objOther) == "/control"
    assert objOther.ask("GET", "/api/me")[1]["name"] == "The admin"
    # The site asks for a second step. The company did that, the password alone does not.
    firm.objOptions.strTwoStep = "needed"
    assert objOther.ask("GET", "/api/state")[0] == 200
    assert firm.objOpen.browser("admin").ask("GET", "/api/state")[0] == 403
    assert objBrowser.ask("POST", "/api/me/company/end", {})[0] == 200
    assert firm.through(firm.objOpen.browser()) == "/control#company=taken"


def test_only_the_browser_that_went_there_comes_back(firm: Firm) -> None:
    """A link from somebody else, a used one and one without the mark open nothing."""
    firm.objOptions.strCompanyRole = "viewer"
    objMine, objOther = firm.objOpen.browser(), firm.objOpen.browser()
    strBack = firm.go(objMine)
    assert objOther.whole("GET", strBack).headers["Location"] == "/control#company=failed"
    assert not firm.lstSent
    dicMark = dict(objMine.dicCookies)
    assert objMine.whole("GET", strBack).headers["Location"] == "/control"
    objMine.dicCookies = dicMark
    assert objMine.whole("GET", strBack).headers["Location"] == "/control#company=failed"
    assert objMine.whole("GET", f"{company.PLACE}/back?error=access_denied").headers["Location"] == "/control#company=failed"
    firm.objOptions.blnCompanyOn = False
    assert objMine.ask("GET", company.PLACE)[0] == 404


@pytest.mark.parametrize(
    "dicWrong",
    [{"aud": "another app"}, {"iss": "https://evil.example"}, {"nonce": "old"}, {"exp": 1}, {"azp": "other"}, {"sub": ""}],
)
def test_an_answer_for_somebody_else_does_not_count(firm: Firm, dicWrong: dict[str, Any]) -> None:
    """It has to be from this company, for this app, for this browser and new."""
    firm.objOptions.strCompanyRole = "viewer"
    firm.dicWho |= dicWrong
    assert firm.through(firm.objOpen.browser()) == "/control#company=failed"
    assert "The company sign-in did not work" in firm.objOpen.objBench.titles()


def test_an_address_that_is_no_company(firm: Firm) -> None:
    """The test button says it, and everybody in the world is never let in."""
    assert firm.objOpen.host.objCompany.test() == f"{ISSUER}/go"
    firm.dicAbout["token_endpoint"] = "http://login.example.com/token"
    with pytest.raises(DownloadError, match="not the address"):
        firm.objOpen.host.objCompany.test()
    firm.dicAbout |= {"token_endpoint": f"{ISSUER}/token", "issuer": "https://elsewhere.example"}
    with pytest.raises(DownloadError, match="not the address"):
        firm.objOpen.host.objCompany.test()
    firm.objOptions.strCompany, firm.objOptions.strCompanyRole = "https://accounts.google.com", "viewer"
    with pytest.raises(company.CompanyError, match="unknown"):
        firm.objOpen.host.objCompany._newcomer("x", firm.dicWho)
