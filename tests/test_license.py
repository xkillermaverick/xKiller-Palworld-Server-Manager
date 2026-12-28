"""Product keys and the parts of the app that need one: who signed a key, how long it counts, and what happens without."""

from __future__ import annotations

import csv
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from conftest import Bench, spin, until
from site_standin import KEY, Site
from xkpal import services
from xkpal.core import account, commercial, productkey
from xkpal.core.paths import AppPaths
from xkpal.core.productkey import KeyProblem, ProductKey
from xkpal.core.signature import signed_by

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import product_keys

DAY = 86400


class Maker:
    """Somebody who can make keys, known to the app for the time of a test."""

    def __init__(self) -> None:
        """Makes a new secret."""
        self.objSecret = Ed25519PrivateKey.generate()
        self.strPublic = product_keys.public_half(self.objSecret)

    def key(self, intNumber: int = 7, strOwner: str = "Wolf Hosting 狼", intDays: int | None = None) -> str:
        """A key that ends in some days, or never."""
        dtmLast = date.today() + timedelta(days=intDays) if intDays is not None else None
        bytText = productkey.pack(ProductKey(intNumber, strOwner, dtmLast))
        return productkey.write(bytText, self.objSecret.sign(bytText))


@pytest.fixture
def maker(monkeypatch: pytest.MonkeyPatch) -> Maker:
    """The app believes this maker and nobody else."""
    objMaker = Maker()
    monkeypatch.setattr(services, "KEY_MAKERS", (objMaker.strPublic,))
    return objMaker


# Signatures


@pytest.mark.parametrize(
    ("strPublic", "strText", "strSignature"),
    [
        (
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
            "",
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24"
            "655141438e7a100b",
        ),
        (
            "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
            "72",
            "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aee"
            "b00d291612bb0c00",
        ),
        (
            "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
            "af82",
            "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28d"
            "c027beceea1ec40a",
        ),
    ],
)
def test_the_examples_of_the_standard(strPublic: str, strText: str, strSignature: str) -> None:
    bytPublic, bytText, bytSignature = map(bytes.fromhex, (strPublic, strText, strSignature))
    assert signed_by(bytPublic, bytText, bytSignature)
    assert not signed_by(bytPublic, bytText + b"!", bytSignature)


def test_every_changed_bit_is_noticed(maker: Maker) -> None:
    bytText = b"For Wolf Hosting"
    bytSignature, bytPublic = maker.objSecret.sign(bytText), bytes.fromhex(maker.strPublic)
    assert signed_by(bytPublic, bytText, bytSignature)
    for intBit in range(0, 512, 37):
        bytWrong = bytearray(bytSignature)
        bytWrong[intBit // 8] ^= 1 << intBit % 8
        assert not signed_by(bytPublic, bytText, bytes(bytWrong)), intBit
    # The same signature written another way would be a second key that nobody made.
    intSecond = int.from_bytes(bytSignature[32:], "little") + 2**252 + 27742317777372353535851937790883648493
    assert not signed_by(bytPublic, bytText, bytSignature[:32] + intSecond.to_bytes(32, "little"))
    assert not signed_by(bytes([255] * 32), bytText, bytSignature)
    assert not signed_by(bytPublic[:-1], bytText, bytSignature)


# Keys


def test_a_key_says_who_and_until_when(maker: Maker) -> None:
    strKey = maker.key(intDays=30)
    # An email breaks a long key into lines.
    objKey = productkey.read(f"  {strKey[:40]}\r\n {strKey[40:]}\n")
    assert (objKey.intNumber, objKey.strOwner, objKey.dtmLast) == (7, "Wolf Hosting 狼", date.today() + timedelta(days=30))
    assert 30 * DAY < objKey.dblUntil - time.time() + DAY < 32 * DAY
    assert productkey.read(maker.key()).dblUntil == 0


def test_a_bad_key_says_why(maker: Maker, monkeypatch: pytest.MonkeyPatch) -> None:
    strKey = maker.key()
    for strBad in ("XKPAL-", "XKPAL-abc", strKey[:-9], "XKPAL-" + "*" * 90, "XKPAL-" + "A" * 9000):
        with pytest.raises(KeyProblem):
            productkey.read(strBad)
    with pytest.raises(KeyProblem, match="not right"):
        productkey.read(Maker().key())
    monkeypatch.setattr(services, "KEYS_TAKEN_BACK", frozenset({7}))
    with pytest.raises(KeyProblem, match="taken back"):
        productkey.read(strKey)
    monkeypatch.setattr(productkey, "FORMAT", 2)
    strNewer = maker.key(8)
    monkeypatch.setattr(productkey, "FORMAT", 1)
    with pytest.raises(KeyProblem, match="Update the app"):
        productkey.read(strNewer)


def test_the_app_knows_its_own_maker() -> None:
    assert services.KEY_MAKERS and all(len(bytes.fromhex(strMaker)) == 32 for strMaker in services.KEY_MAKERS)


def test_the_program_that_makes_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pthSecret = tmp_path / product_keys.SECRET
    product_keys.new_secret(pthSecret)
    with pytest.raises(SystemExit, match="there already"):
        product_keys.new_secret(pthSecret)
    with pytest.raises(SystemExit, match="does not know"):
        product_keys.make(pthSecret, "Wolf", 0)
    objSecret = product_keys.serialization.load_pem_private_key(pthSecret.read_bytes(), None)
    monkeypatch.setattr(services, "KEY_MAKERS", (product_keys.public_half(objSecret),))
    lstKeys = [product_keys.make(pthSecret, "  Wolf,  Hosting ", 365), product_keys.make(pthSecret, "Fox", 0)]
    assert [productkey.read(strKey).strOwner for strKey in lstKeys] == ["Wolf, Hosting", "Fox"]
    with (tmp_path / product_keys.LIST).open(encoding="utf-8", newline="") as filList:
        assert [(dicOne["number"], dicOne["key"]) for dicOne in csv.DictReader(filList)] == [
            ("1", lstKeys[0]),
            ("2", lstKeys[1]),
        ]


# The license of the app


def test_a_signed_key_never_needs_the_website(bench: Bench, site: Site, maker: Maker) -> None:
    objEngine = bench.objEngine
    objEngine.settings.objRemote.blnOffline = True
    objEngine.objWebsite.apply()
    account.use_key(objEngine, maker.key())
    assert commercial.licensed(objEngine) and account.activated(objEngine)
    assert objEngine.settings.objRemote.objKey.strAccount == "Wolf Hosting 狼"
    objEngine.settings.objRemote.blnOffline = False
    objEngine.objWebsite.apply()
    assert account.look(objEngine, blnAll=True) and account.leave(objEngine, account.KEY)
    assert not commercial.licensed(objEngine) and not account.has_key(objEngine)
    assert not site.named("activate") and not site.named("activate/look")
    # The other kind of key asks the website, and is a license as well.
    account.use_key(objEngine, KEY)
    assert commercial.licensed(objEngine)


def test_the_website_can_give_other_kinds(bench: Bench, site: Site) -> None:
    site.dicKey["commercial"] = False
    account.use_key(bench.objEngine, KEY)
    assert account.activated(bench.objEngine) and not commercial.licensed(bench.objEngine)
    site.dicKey.update(commercial=True, until=time.time() - 5)
    account.use_key(bench.objEngine, KEY)
    assert not commercial.licensed(bench.objEngine)
    assert account.describe(bench.objEngine.settings.objRemote.objKey)[0].startswith("Ended on ")


def test_a_key_ends(bench: Bench, maker: Maker) -> None:
    objEngine = bench.objEngine
    with pytest.raises(KeyProblem, match="ended on"):
        account.use_key(objEngine, maker.key(intDays=-2))
    account.use_key(objEngine, maker.key(intDays=0))
    assert commercial.licensed(objEngine)
    assert "ends on" in objEngine.objLicense.notice
    objEngine.objLicense.read()
    assert not objEngine.objLicense.notice
    account.use_key(objEngine, maker.key(intDays=90))
    assert not objEngine.objLicense.notice
    objEngine.settings.objRemote.objKey.dblUntil = time.time() - 1
    assert not commercial.licensed(objEngine)


def test_a_key_that_a_new_version_does_not_take(bench: Bench, maker: Maker, monkeypatch: pytest.MonkeyPatch) -> None:
    account.use_key(bench.objEngine, maker.key())
    account.check_key(bench.objEngine)
    assert commercial.licensed(bench.objEngine)
    monkeypatch.setattr(services, "KEYS_TAKEN_BACK", frozenset({7}))
    account.check_key(bench.objEngine)
    assert not commercial.licensed(bench.objEngine) and not account.has_key(bench.objEngine)
    assert "taken back" in account.describe(bench.objEngine.settings.objRemote.objKey)[0]


def test_one_key_counts_for_every_server_here(bench: Bench, maker: Maker) -> None:
    objEngine = bench.objEngine
    objMine, objOther = AppPaths(Path("/data")), AppPaths(Path("/data/servers/Second"), "Second")
    assert objMine.license == objOther.license == Path("/data/license.txt")
    # Another window entered it, or somebody put the file there.
    objEngine.objPaths.license.write_text(f"{maker.key()}\n")
    account.check_key(objEngine)
    assert commercial.licensed(objEngine) and not account.token(objEngine, account.KEY)
    objEngine.objPaths.license.write_text("Something else")
    account.check_key(objEngine)
    assert not commercial.licensed(objEngine) and objEngine.settings.objRemote.objKey.strRefused
    account.use_key(objEngine, maker.key())
    objEngine.objPaths.license.unlink()
    account.check_key(objEngine)
    assert not commercial.licensed(objEngine) and not objEngine.settings.objRemote.objKey.strRefused


def test_a_license_says_which_kind_it_is(bench: Bench, maker: Maker) -> None:
    account.use_key(bench.objEngine, maker.key(intDays=100))
    assert account.describe(bench.objEngine.settings.objRemote.objKey)[0].startswith("Subscription until ")
    account.use_key(bench.objEngine, maker.key())
    assert account.describe(bench.objEngine.settings.objRemote.objKey)[0] == "Perpetual license."


# The parts that need it


def test_only_renting_out_needs_a_license(bench: Bench, maker: Maker) -> None:
    from xkpal.core.features import FEATURES

    objFeatures = bench.objEngine.objFeatures
    assert [objOne.strId for objOne in FEATURES if objOne.blnCommercial] == ["customers"]
    assert [objOne.strId for objOne in FEATURES if not objFeatures.may_use(objOne.strId)] == ["customers"]
    assert commercial.left(bench.objEngine) is None and not bench.objEngine.objLicense.notice
    account.use_key(bench.objEngine, maker.key())
    assert objFeatures.may_use("customers")


def test_customers_go_on_for_a_month_and_come_back(bench: Bench, maker: Maker) -> None:
    objEngine, objLicense = bench.objEngine, bench.objEngine.objLicense
    objUse = objEngine.settings.objUse
    bench.enable("customers")
    until(lambda: objEngine.objFeatures.get("customers") and objUse.dblUnlicensed)
    assert commercial.left(objEngine) == commercial.GRACE
    assert "stops on" in objLicense.notice
    objLicense.read()
    assert not objLicense.notice
    # A week before the end it is said once more.
    objUse.dblUnlicensed -= 24 * DAY
    assert "stops on" in objLicense.notice and commercial.left(objEngine) == 6
    objLicense.read()
    objUse.dblUnlicensed -= 6.5 * DAY
    assert commercial.left(objEngine) == 0 and "paused" in objLicense.notice
    objLicense.settle()
    until(lambda: objEngine.objFeatures.get("customers") is None)
    # Turning it off and on again gives no new month.
    objEngine.settings.dicFeatures["customers"] = False
    assert not objEngine.objFeatures.may_use("customers") and not objLicense.notice
    objEngine.settings.dicFeatures["customers"] = True
    objLicense.settle()
    assert not objEngine.objFeatures.may_use("customers")
    account.use_key(objEngine, maker.key())
    until(lambda: objEngine.objFeatures.get("customers"))
    assert not objUse.dblUnlicensed and not objUse.lstAnswered and not objLicense.notice


# The window


def test_the_question_takes_the_key(window: Any, maker: Maker) -> None:
    from PySide6.QtCore import QTimer

    from xkpal.ui.license import NeedsLicense

    objAsk = NeedsLicense(window)
    assert not objAsk.btnGo.isEnabled()

    def answer() -> None:
        """First a wrong key, then the right one."""
        objAsk.txtKey.setText(Maker().key())
        objAsk.accept()
        spin(lambda: not objAsk.lblProblem.isHidden())
        assert "not right" in objAsk.lblProblem.text()
        objAsk.txtKey.setText(maker.key())
        assert objAsk.lblProblem.isHidden()
        objAsk.accept()

    QTimer.singleShot(0, answer)
    assert objAsk.exec() == NeedsLicense.DialogCode.Accepted
    assert commercial.licensed(window.objEngine)


def test_the_card_shows_the_license(window: Any, maker: Maker, answers: list) -> None:
    window.open("about:Commercial license")
    pnlCard = window.page.wgtLicense
    assert pnlCard.wgtType.isVisible() and not pnlCard.btnRemove.isVisible()
    pnlCard.txtKey.setText(maker.key(intDays=100))
    pnlCard._use()
    spin(lambda: not pnlCard.txtKey.text())
    assert pnlCard.lblOwner.text() == "Wolf Hosting 狼" and "Subscription until" in pnlCard.lblSays.text()
    assert pnlCard.btnRemove.isVisible() and not pnlCard.wgtType.isVisible()
    answers.append(lambda _objAsk: True)
    pnlCard._remove()
    spin(lambda: pnlCard.wgtType.isVisible())
    assert not account.has_key(window.objEngine)


def test_the_message_at_the_top_can_be_put_away(window: Any) -> None:
    window.objEngine.settings.dicFeatures["customers"] = True
    window.objEngine.objLicense.settle()
    window._refresh()
    assert "commercial license" in window.wgtStanding.lblWords.text()
    window.wgtStanding.btnSecond.click()
    assert window.wgtStanding.isHidden()
