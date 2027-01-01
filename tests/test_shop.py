"""The owner's shop: signatures, orders, payments that stop, Stripe's events, and the module for WHMCS."""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from test_customers import Rented, rented
from test_site_server import PASSWORD, Browser
from xkpal.core.business import signed
from xkpal.core.business.shops import secret_name

__all__ = ["rented"]

MODULE = Path(__file__).parent.parent / "shop" / "whmcs" / "modules" / "servers" / "palworld" / "palworld.php"
# Made up for these tests, and written in two parts so that nobody takes it for a real one.
STRIPE_SECRET = "whsec_" + "0123456789abcdefghijklmnop"
SESSION = "cs_live_a1b2c3d4e5f6g7h8i9j0k1l2m3"


class Selling:
    """The owner's shop, as it would talk to the manager."""

    def __init__(self, objRented: Rented) -> None:
        """Turns both kinds of shop on, the way the page does it."""
        self.objRented, self.objBoss = objRented, objRented.browser("Boss")
        self.strKey = self.set_up("order")
        self.set_up("stripe", STRIPE_SECRET)

    def set_up(self, strId: str, strSecret: str = "") -> str:
        """Gives a shop its key and turns it on."""
        intStatus, dicSaid = self.objBoss.ask("POST", "/api/shop/key", {"id": strId, "key": strSecret})
        assert intStatus == 200
        assert self.objBoss.ask("POST", "/api/shop/switch", {"id": strId, "on": True})[0] == 200
        return dicSaid.get("key", "")

    def ready(self, *lstServers: str) -> None:
        """Chooses the servers to hand out."""
        assert self.objBoss.ask("POST", "/api/shop/ready", {"servers": list(lstServers)})[0] == 200

    def send(self, strKind: str, bytBody: bytes, strHeader: str) -> tuple[int, dict[str, Any]]:
        """One message, without anything a browser would send along."""
        strName = {"order": signed.HEADER, "stripe": signed.STRIPE_HEADER}[strKind]
        objAsk = urllib.request.Request(
            f"http://127.0.0.1:{self.objRented.server.intPort}/shop/{strKind}", bytBody, {strName: strHeader}
        )
        try:
            with urllib.request.urlopen(objAsk, timeout=30) as filAnswer:
                return filAnswer.status, json.load(filAnswer)
        except urllib.error.HTTPError as excError:
            return excError.code, json.load(excError)

    def order(self, strDo: str, strOrder: str = "7", **dicMore: Any) -> tuple[int, dict[str, Any]]:
        """One message in the app's own way."""
        bytBody = json.dumps({"do": strDo, "order": strOrder, "once": secrets.token_hex(8)} | dicMore).encode()
        return self.send("order", bytBody, signed.sign(self.strKey, bytBody))

    def event(self, strType: str, dicWhat: dict[str, Any], dblAt: float | None = None) -> int:
        """One event from Stripe."""
        dicEvent = {"object": "event", "type": strType, "created": int(dblAt or time.time()), "data": {"object": dicWhat}}
        bytBody = json.dumps(dicEvent).encode()
        return self.send("stripe", bytBody, signed.sign(STRIPE_SECRET, bytBody) + ",v0=abc,destination=we_1")[0]

    def row(self) -> dict[str, Any]:
        """The only customer, as the page shows them."""
        dicAll = self.objBoss.ask("GET", "/api/customers")[1]
        assert len(dicAll["customers"]) == 1
        return dicAll["customers"][0]

    def shop(self, strId: str) -> dict[str, Any]:
        """How the page shows a shop."""
        return next(dicOne for dicOne in self.objBoss.ask("GET", "/api/customers")[1]["shops"] if dicOne["id"] == strId)


@pytest.fixture
def selling(rented: Rented) -> Selling:
    """A shop that is set up."""
    return Selling(rented)


def test_signatures() -> None:
    """Right, wrong, old, and used twice."""
    objChecker, strSecret, bytBody = signed.Checker(), signed.new_secret(), b'{"do":"test"}'
    strGood = signed.sign(strSecret, bytBody)
    objChecker.check(strSecret, strGood, bytBody)
    with pytest.raises(signed.NotSigned, match="before"):
        objChecker.check(strSecret, strGood, bytBody)
    objChecker.check(strSecret, strGood, bytBody, blnOnce=False)
    lstBad = [
        ("", bytBody),
        ("t=,v1=", bytBody),
        ("v1=" + "0" * 64, bytBody),
        (strGood, bytBody + b" "),
        (strGood.replace("v1", "v0"), bytBody),
        (signed.sign(strSecret, bytBody, time.time() - 400), bytBody),
        (signed.sign(strSecret, bytBody, time.time() + 400), bytBody),
        (signed.sign(signed.new_secret(), bytBody), bytBody),
        ("t=" + "9" * 500 + ",v1=é", bytBody),
    ]
    for strHeader, bytOne in lstBad:
        with pytest.raises(signed.NotSigned):
            objChecker.check(strSecret, strHeader, bytOne)
    with pytest.raises(signed.NotSigned):
        objChecker.check("", signed.sign("", bytBody), bytBody)


def test_nothing_happens_without_a_right_signature(rented: Rented) -> None:
    """A shop that is off is not there, and a stranger gets nothing from one that is on."""
    bytBody = b'{"do":"create","order":"1","name":"Thief"}'
    objSelling = Selling(rented)
    assert objSelling.send("order", bytBody, signed.sign(signed.new_secret(), bytBody))[0] == 403
    assert objSelling.shop("order")["problem"] == "The signature is wrong."
    # A key of one shop opens nothing at another one.
    assert objSelling.send("stripe", bytBody, signed.sign(objSelling.strKey, bytBody))[0] == 403
    assert objSelling.objBoss.ask("GET", "/api/customers")[1]["customers"] == []
    assert objSelling.objBoss.ask("POST", "/api/shop/switch", {"id": "order", "on": False})[0] == 200
    assert objSelling.order("test")[0] == 404
    # Somebody who may not manage people cannot make a key, and nobody can without signing in.
    assert Browser(rented.server).ask("POST", "/api/shop/key", {"id": "order"})[0] == 401
    _strId, objWolf = rented.customer(rented.strFar)
    assert objWolf.ask("POST", "/api/shop/key", {"id": "order"})[0] == 403


def test_an_order_from_beginning_to_end(selling: Selling) -> None:
    """Paid, not paid, paid again, another plan, over."""
    objRented = selling.objRented
    selling.ready(objRented.strFar)
    dicAsked = {"name": "Clan  Wolf", "players": 16, "people": 2, "memory": 8}
    intStatus, dicSaid = selling.order("create", **dicAsked)
    assert (intStatus, dicSaid["servers"], dicSaid["waiting"], dicSaid["joined"]) == (200, 1, 0, False)
    strInvite = dicSaid["link"].partition("#invite=")[2]
    # Asked again, the same customer comes back, with an invitation that works.
    intStatus, dicAgain = selling.order("create", **dicAsked)
    strAgain = dicAgain["link"].partition("#invite=")[2]
    assert intStatus == 200 and strAgain and strAgain != strInvite and selling.row()["name"] == "Clan Wolf"
    objWolf = objRented.join(strAgain, "Clan Wolf")
    assert len(objWolf.ask("GET", "/api/me")[1]["servers"]) == 1
    # With a password the link only leads to the sign-in page, so nobody in the shop can take the account over.
    assert selling.order("open")[1]["link"].endswith("/control")
    assert selling.order("create", **dicAsked)[1]["link"].endswith("/control")

    assert selling.order("pause", why="")[1]["paused"]
    assert selling.row()["paused"] == "The payment is missing."
    assert not selling.order("resume")[1]["paused"]
    # What the owner paused, a payment does not end.
    strId = selling.row()["id"]
    assert selling.objBoss.ask("POST", "/api/customers/pause", {"id": strId, "paused": True, "why": "Cheating"})[0] == 200
    assert selling.order("resume")[1]["paused"]
    assert selling.objBoss.ask("POST", "/api/customers/pause", {"id": strId, "paused": False})[0] == 200

    assert selling.order("change", players=8, servers=2)[1]["waiting"] == 1
    assert (selling.row()["players"], selling.row()["people"]) == (8, 2)
    assert selling.order("change", disk="20")[0] == 200
    assert selling.row()["limits"] == {"memory": 8, "cores": 0, "disk": 20, "backups": 0}
    assert selling.order("remove")[0] == 200
    assert selling.order("remove")[0] == 200
    assert objWolf.ask("GET", "/api/me")[0] == 401
    # An old message cannot bring it back, and the server is not handed out again by itself.
    assert selling.order("create", **dicAsked)[0] == 409
    assert selling.objBoss.ask("GET", "/api/customers")[1]["ready"] == []
    assert selling.order("look")[0] == 409


def test_whoever_waits_gets_the_next_free_server(selling: Selling) -> None:
    """Without a free server the customer still exists, and gets one as soon as there is one."""
    assert selling.order("create", name="First")[1]["waiting"] == 1
    assert selling.order("create", "8", name="First")[1]["name"] == "First 2"
    assert selling.order("create", "9", name="")[1]["name"] == "Order 9"
    selling.ready(selling.objRented.strFar)
    assert selling.order("look")[1] | {"order": ""} == {
        "order": "",
        "name": "First",
        "servers": 1,
        "waiting": 0,
        "paused": False,
        "joined": False,
    }
    assert selling.order("look", "8")[1]["waiting"] == 1


def test_stripe(selling: Selling) -> None:
    """A checkout, a buyer who comes back from it, a card that stops working, and the end."""
    selling.ready(selling.objRented.strFar)
    dicBought = {
        "id": SESSION,
        "object": "checkout.session",
        "payment_status": "unpaid",
        "subscription": "sub_1",
        "metadata": {"servers": "1", "players": "10", "backups": "7"},
        "customer_details": {"name": None, "email": "wolf@example.com"},
    }
    objBuyer = Browser(selling.objRented.server)
    dicPaid = dicBought | {"payment_status": "paid"}
    dblStart = time.time() - 100
    assert selling.event("checkout.session.completed", dicBought) == 200
    assert selling.event("checkout.session.completed", dicPaid | {"metadata": {}}) == 200
    assert objBuyer.ask("POST", "/api/claim", {"order": SESSION})[1] == {"wait": True}
    assert selling.event("checkout.session.async_payment_succeeded", dicPaid, dblStart) == 200
    assert selling.event("checkout.session.completed", dicPaid, dblStart) == 200
    assert (selling.row()["name"], selling.row()["players"], selling.row()["order"]) == ("wolf", 10, "sub_1")
    assert selling.row()["limits"]["backups"] == 7
    assert objBuyer.ask("POST", "/api/claim", {"order": "sub_1"})[1] == {"wait": True}
    dicClaim = objBuyer.ask("POST", "/api/claim", {"order": SESSION})[1]
    assert objBuyer.ask("POST", "/api/accept", {"invite": dicClaim["invite"], "password": PASSWORD})[0] == 200
    # From now on the number of the checkout opens nothing any more.
    assert objBuyer.ask("POST", "/api/claim", {"order": SESSION})[1] == {"name": "wolf", "invite": ""}

    dicBill = {"parent": {"subscription_details": {"subscription": "sub_1"}}, "next_payment_attempt": 1}
    assert selling.event("invoice.payment_failed", dicBill, dblStart + 10) == 200
    assert not selling.row()["paused"]
    assert selling.event("invoice.payment_failed", dicBill | {"next_payment_attempt": None}, dblStart + 20) == 200
    assert selling.row()["paused"] == "The payment is missing."
    # An older message that arrives late changes nothing.
    assert selling.event("invoice.paid", dicBill, dblStart + 15) == 200
    assert selling.row()["paused"]
    assert selling.event("invoice.paid", {"subscription": "sub_1"}, dblStart + 30) == 200
    assert not selling.row()["paused"]
    assert selling.event("customer.subscription.updated", {"id": "sub_1", "status": "past_due"}, dblStart + 40) == 200
    assert not selling.row()["paused"]
    assert selling.event("customer.subscription.updated", {"id": "sub_1", "status": "unpaid"}, dblStart + 50) == 200
    assert selling.row()["paused"]
    assert selling.event("customer.subscription.updated", {"id": "sub_1", "status": "active"}, dblStart + 60) == 200
    assert not selling.row()["paused"]
    assert selling.event("customer.subscription.deleted", {"id": "sub_1"}, dblStart + 55) == 200
    assert selling.row()["paused"] == "The subscription has ended."
    # Things that are none of our business get a friendly answer, or Stripe sends them again for days.
    assert selling.event("invoice.paid", {"subscription": "sub_other"}) == 200
    assert selling.event("product.created", {"id": "prod_1"}) == 200
    assert selling.event("customer.subscription.deleted", {"id": "sub_2"}) == 200
    assert selling.event("checkout.session.completed", dicPaid | {"id": SESSION + "2", "subscription": "sub_2"}) == 200
    assert selling.row()["order"] == "sub_1"


def test_something_paid_once_ends_by_itself(selling: Selling) -> None:
    """Without a subscription the metadata says how many days were bought."""
    dicBought = {
        "id": SESSION,
        "payment_status": "paid",
        "metadata": {"servers": "1", "days": "30"},
        "customer_details": {"name": "Wolf"},
    }
    dblAt = int(time.time())
    assert selling.event("checkout.session.completed", dicBought, dblAt) == 200
    assert selling.row()["until"] == dblAt + 30 * 86400
    assert selling.shop("stripe")["heard"] and not selling.shop("stripe")["problem"]
    bytThin = b'{"object":"v2.core.event","type":"v1.invoice.paid"}'
    assert selling.send("stripe", bytThin, signed.sign(STRIPE_SECRET, bytThin))[0] == 409
    assert "Snapshot" in selling.shop("stripe")["problem"]


def test_the_keys_stay_secret(selling: Selling) -> None:
    """Neither the page nor a file on the disk shows a key again."""
    assert selling.strKey.startswith(signed.BEGINNING)
    assert selling.strKey not in json.dumps(selling.objBoss.ask("GET", "/api/customers")[1])
    objEngine = selling.objRented.objEngine
    assert objEngine.objSecrets.get(secret_name("order")) == selling.strKey
    assert not [
        pthOne
        for pthOne in objEngine.objPaths.pthRoot.rglob("*")
        if pthOne.is_file() and selling.strKey.encode() in pthOne.read_bytes()
    ]


_PLAY = """
define('WHMCS', true);
function logModuleCall(...$lstAll) { fwrite(STDERR, json_encode($lstAll)); }
require $argv[1];
$dicParams = json_decode($argv[2], true);
$strFunction = 'palworld_' . $argv[3];
echo json_encode($strFunction($dicParams));
"""


@pytest.mark.skipif(not (os.environ.get("PHP") or shutil.which("php")), reason="needs PHP")
def test_the_whmcs_module(selling: Selling, tmp_path: Path) -> None:
    """The module, run by a real PHP, the way WHMCS calls it."""
    selling.ready(selling.objRented.strFar)
    pthPlay = tmp_path / "play.php"
    pthPlay.write_text(f"<?php{_PLAY}", encoding="utf-8")
    dicParams = {
        "serviceid": 12,
        "serverhostname": "127.0.0.1",
        "serverport": str(selling.objRented.server.intPort),
        "serversecure": False,
        "serveraccesshash": selling.strKey,
        "serverpassword": "",
        "configoption1": "1",
        "configoption2": "20",
        "configoption3": "3",
        "clientsdetails": {"firstname": "Ana", "lastname": "Müller"},
    }

    def play(strFunction: str, **dicMore: Any) -> Any:
        """Calls one function of the module."""
        objDone = subprocess.run(
            [os.environ.get("PHP") or "php", str(pthPlay), str(MODULE), json.dumps(dicParams | dicMore), strFunction],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=True,
        )
        assert selling.strKey not in objDone.stdout
        return json.loads(objDone.stdout)

    assert play("TestConnection") == {"success": True, "error": ""}
    assert not play("TestConnection", serveraccesshash="x" * 40)["success"]
    assert "Secure" in play("TestConnection", serverhostname="example.com")["error"]
    assert play("CreateAccount") == "success"
    assert (selling.row()["name"], selling.row()["players"], selling.row()["order"]) == ("Ana Müller", 20, "whmcs-12")
    assert "#invite=" in play("ServiceSingleSignOn")["redirectTo"]
    assert play("SuspendAccount", suspendreason="Overdue") == "success"
    assert selling.row()["paused"] == "Overdue"
    assert play("UnsuspendAccount") == "success"
    assert play("ChangePackage", configoption2="8", configoption5="4") == "success"
    assert (selling.row()["players"], selling.row()["limits"]["cores"]) == (8, 4)
    assert play("TerminateAccount") == "success"
    assert play("SuspendAccount") == "There is no such order."


@pytest.mark.skipif(not (os.environ.get("PHP") or shutil.which("php")), reason="needs PHP")
@pytest.mark.parametrize("strShop", ["paymenter", "blesta", "wemx"])
def test_the_modules_of_other_shops(selling: Selling, tmp_path: Path, strShop: str) -> None:
    """Each module, run by a real PHP. Only the shop around it is a stand-in."""
    selling.ready(selling.objRented.strFar)
    pthRoot = Path(__file__).parent
    strUrl = f"http://127.0.0.1:{selling.objRented.server.intPort}/"

    def play(strDo: str, strAt: str = strUrl, strKey: str = selling.strKey, **dicPlan: int) -> dict[str, Any]:
        """Lets the shop do one thing."""
        objDone = subprocess.run(
            [
                os.environ.get("PHP") or "php",
                str(pthRoot / "shops" / f"{strShop}.php"),
                str(pthRoot.parent / "shop" / strShop),
                *(strAt, strKey, strDo, json.dumps({"servers": 1, "players": 20, "people": 3} | dicPlan)),
                str(tmp_path / "kept.json"),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=True,
        )
        assert selling.strKey not in objDone.stdout and not objDone.stderr
        return json.loads(objDone.stdout)

    assert play("test") == {"said": True}
    assert "problem" in play("test", strKey="x" * 40)
    assert "problem" in play("test", "http://example.com")
    assert "said" in play("create")
    dicRow = selling.row()
    assert (dicRow["name"], dicRow["players"], dicRow["limits"]["memory"]) == ("Ana Müller", 20, 0)
    assert dicRow["order"].startswith(f"{strShop}-")
    assert "#invite=" in play("open")["said"]
    assert "said" in play("pause") and selling.row()["paused"]
    assert "said" in play("resume") and not selling.row()["paused"]
    assert "said" in play("change", players=8, cores=4)
    assert (selling.row()["players"], selling.row()["limits"]["cores"]) == (8, 4)
    assert "said" in play("remove")
    assert play("pause") == {"problem": "There is no such order."}


def test_the_modules_send_their_messages_the_same_way() -> None:
    """Each has its own copy of the same file. Only the namespace is another one."""
    pthShop = Path(__file__).parent.parent / "shop"
    lstFiles = [*pthShop.rglob("PalworldManager.php"), *pthShop.rglob("palworld_manager.php")]
    setTexts = {re.sub(r"\nnamespace [^;]+;\n", "", pthFile.read_text("utf-8")) for pthFile in lstFiles}
    assert len(lstFiles) == 3 and len(setTexts) == 1
