"""The name that follows this connection: what each service is told, and what happens after its answer."""

from __future__ import annotations

import json

import pytest

from conftest import until
from xkpal.core import addresses
from xkpal.core.hosting import namehosts
from xkpal.core.hosting.namehosts import BY_ID, HOSTS, Later, Refused, Wish
from xkpal.core.parts.homename import SECRET

WISH = Wish("play.example.com", "me", "secret", "dyn.example.org", "203.0.113.9")


class Service:
    """Stands in for a service: remembers every question and answers from a list."""

    def __init__(self, *tupAnswers: tuple[int, str]) -> None:
        """The last answer is given again and again."""
        self.lstAsked: list[tuple[str, dict, object, str]] = []
        self.lstAnswers = list(tupAnswers)

    def __call__(self, strUrl: str, dicHeaders=None, varBody=None, strHow: str = "") -> tuple[int, str]:
        """Answers."""
        self.lstAsked.append((strUrl, dicHeaders or {}, varBody, strHow))
        return self.lstAnswers.pop(0) if len(self.lstAnswers) > 1 else self.lstAnswers[0]


@pytest.fixture
def serve(monkeypatch):
    """Puts a stand-in in front of every service."""

    def put(*tupAnswers: tuple[int, str]) -> Service:
        """Puts it there."""
        objService = Service(*tupAnswers)
        monkeypatch.setattr(namehosts, "_ask", objService)
        return objService

    return put


def tell(strId: str, objWish: Wish = WISH) -> None:
    """Tells one service."""
    BY_ID[strId].fncTell(BY_ID[strId], objWish)


def test_every_service_has_all_it_needs() -> None:
    """No service is in the list twice, and every page is a safe one."""
    assert len(BY_ID) == len(HOSTS)
    for objHost in HOSTS:
        assert objHost.strPage.startswith("https://") or objHost.strId == "other"
        assert not objHost.strProgram or objHost.strProgramPage.startswith("https://")


@pytest.mark.parametrize("strId", [objHost.strId for objHost in HOSTS if objHost.fncTell is namehosts._common])
def test_common_rules(serve, strId: str) -> None:
    """The name, the address and the password arrive the way dyn.com once wrote it down."""
    objService = serve((200, "good 203.0.113.9"))
    tell(strId)
    strUrl, dicHeaders, _varBody, _strHow = objService.lstAsked[0]
    assert strUrl.startswith("https://") and "hostname=play.example.com" in strUrl and "myip=203.0.113.9" in strUrl
    assert strUrl.count("?") == 1
    assert dicHeaders["Authorization"].startswith("Basic ")
    if strId == "other":
        assert strUrl.startswith("https://dyn.example.org/nic/update?")


@pytest.mark.parametrize(
    ("strSaid", "typError"),
    [
        ("badauth", Refused),
        ("nohost", Refused),
        ("abuse", Refused),
        ("911", Later),
        ("good 127.0.0.1", Refused),
        ("what", Refused),
    ],
)
def test_common_answers(serve, strSaid: str, typError: type[Exception]) -> None:
    """A no is a no, and a problem of the service itself is only a break."""
    serve((200, strSaid))
    with pytest.raises(typError):
        tell("noip")


def test_same_address_is_fine(serve) -> None:
    """\"Nothing changed\" is a good answer too."""
    serve((200, "nochg 203.0.113.9"))
    tell("dynu")


def test_duckdns(serve) -> None:
    """DuckDNS wants only the front of the name, with or without the rest."""
    objService = serve((200, "OK"))
    tell("duckdns", Wish("mine.duckdns.org", "", "token", "", "203.0.113.9"))
    tell("duckdns", Wish("mine", "", "token", "", "203.0.113.9"))
    assert all("domains=mine&" in strUrl for strUrl, *_ in objService.lstAsked)
    serve((200, "KO"))
    with pytest.raises(Refused):
        tell("duckdns")


def test_namecheap(serve) -> None:
    """Namecheap wants the name in two halves, and finds the right cut for domains such as example.co.uk."""
    objService = serve((200, "<ErrCount>0</ErrCount>"))
    tell("namecheap")
    assert "host=play&domain=example.com&" in objService.lstAsked[0][0]
    objService = serve((200, "<ErrCount>1</ErrCount><Err1>Domain name not found</Err1>"), (200, "<ErrCount>0</ErrCount>"))
    tell("namecheap", Wish("play.example.co.uk", "", "secret", "", "203.0.113.9"))
    assert "host=play&domain=example.co.uk&" in objService.lstAsked[1][0]


def test_cloudflare(serve) -> None:
    """Finds the domain, changes a record that is there and leaves a right one alone."""
    tupZone = (200, json.dumps({"success": True, "result": [{"id": "z"}]}))
    tupRecord = (200, json.dumps({"success": True, "result": [{"id": "r", "content": "198.51.100.1"}]}))
    objService = serve(tupZone, tupRecord, (200, json.dumps({"success": True})))
    tell("cloudflare")
    strUrl, _dicHeaders, varBody, strHow = objService.lstAsked[-1]
    assert (strUrl.endswith("/z/dns_records/r"), varBody, strHow) == (True, {"content": "203.0.113.9"}, "PATCH")
    objService = serve(tupZone, (200, json.dumps({"success": True, "result": [{"id": "r", "content": "203.0.113.9"}]})))
    tell("cloudflare")
    assert len(objService.lstAsked) == 2
    serve((403, json.dumps({"success": False})))
    with pytest.raises(Refused):
        tell("cloudflare")


@pytest.mark.parametrize(
    ("strId", "tupFirst", "tupNew"),
    [
        ("porkbun", (200, '{"status": "SUCCESS", "records": []}'), (200, '{"status": "SUCCESS"}')),
        ("digitalocean", (200, '{"domain_records": []}'), (201, '{"domain_record": {}}')),
        ("gandi", (404, "{}"), (201, "{}")),
    ],
)
def test_the_others_make_a_record(serve, strId: str, tupFirst: tuple[int, str], tupNew: tuple[int, str]) -> None:
    """A name without a record gets one."""
    objService = serve(tupFirst, tupNew)
    tell(strId)
    assert "203.0.113.9" in json.dumps(objService.lstAsked[-1][2])


def test_password_never_goes_unprotected() -> None:
    """An address without encryption is refused before anything is sent."""
    with pytest.raises(Refused):
        tell("other", Wish("play.example.com", "me", "secret", "http://dyn.example.org/nic/update", "203.0.113.9"))


def test_the_part_follows(bench, serve, monkeypatch) -> None:
    """It tells the service once for each address, stops after a no, and tries again when something changes."""
    lstNow = ["203.0.113.9"]
    monkeypatch.setattr(addresses, "internet", lambda: lstNow[0])
    objService = serve((200, "good"))
    objOptions = bench.objEngine.settings.objHomeName
    objOptions.strService, objOptions.strName, objOptions.strUser = "dynu", "play.example.com", "me"
    bench.enable("home_name")
    until(lambda: bench.objEngine.objFeatures.get("home_name"))
    objWork = bench.objEngine.objFeatures.get("home_name")
    assert objWork.missing == "Type in: Password."
    bench.objEngine.objSecrets.set(SECRET, "secret")
    until(lambda: objWork.told() == "203.0.113.9")
    objWork.look()
    assert len(objService.lstAsked) == 1
    lstNow[0] = "198.51.100.7"
    objWork.look()
    assert objWork.told() == "198.51.100.7" and len(objService.lstAsked) == 2
    assert "Your internet address changed" in bench.titles()

    objService.lstAnswers = [(200, "badauth")]
    lstNow[0] = "198.51.100.8"
    objWork.again()
    objWork.look()
    until(lambda: objWork._blnRefused)
    intAsked = len(objService.lstAsked)
    objWork.tick(10**9)
    assert len(objService.lstAsked) == intAsked and "password" in objWork.strProblem

    def nothing() -> str:
        """Stands in for a computer without the internet."""
        raise OSError

    monkeypatch.setattr(addresses, "internet", nothing)
    objWork.again()
    objWork.look()
    assert objWork.strProblem and not objWork._blnRefused


def test_the_card(window, serve, monkeypatch) -> None:
    """The card asks for what the service wants, and forgets the password when another service is chosen."""
    monkeypatch.setattr(addresses, "internet", lambda: "203.0.113.9")
    serve((200, "OK"))
    objEngine = window.objEngine
    window.open("server")
    pnlCard = window.page.pnlName
    pnlCard.chkPower.setChecked(True)
    pnlCard.cboService.setCurrentIndex(pnlCard.cboService.findData("duckdns"))
    objEngine.settings.objHomeName.strName = "mine.duckdns.org"
    pnlCard.txtKey.setText("token")
    pnlCard.txtKey.returnPressed.emit()
    assert objEngine.objSecrets.has(SECRET)
    objEngine.save_settings()
    until(lambda: pnlCard.runtime and pnlCard.runtime.told())
    pnlCard.show_state()
    assert "203.0.113.9" in pnlCard.lblState.text()
    pnlCard.cboService.setCurrentIndex(pnlCard.cboService.findData("noip"))
    assert not objEngine.objSecrets.has(SECRET) and not pnlCard.btnOwn.isHidden()
