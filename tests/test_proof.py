"""Only what the website signed counts: a false website, an old answer and a changed settings file get nowhere."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import Bench, until
from site_standin import KEY, Site
from test_remote import sign_in
from xkpal import services
from xkpal.core import account, commercial, free, proof, remote
from xkpal.core.website import Website

DAY = 86400


@pytest.fixture
def asked(bench: Bench, site: Site) -> Site:
    """The website, after the app asked it once."""
    assert bench.objEngine.objWebsite.ask_now()
    return site


def _plain(dicAnswer: dict) -> dict:
    """The answer of a website that does not sign."""
    return {strName: varValue for strName, varValue in dicAnswer.items() if strName not in ("signed", "signature")}


def _other(dicAnswer: dict) -> dict:
    """The words were changed after they were signed."""
    return {**dicAnswer, "signed": dicAnswer["signed"].replace("false", "true").replace("none", "open") + " "}


@pytest.mark.parametrize("change", [_plain, _other])
def test_a_false_website_changes_nothing(bench: Bench, asked: Site, change) -> None:
    objEngine = bench.objEngine
    asked.dicSettings["free"] = {"part.backups": False, "business.customers": True}
    asked.dicMe |= {"active": True, "commercial": True}
    asked.fncTamper = change
    assert not objEngine.objWebsite.ask_now()
    assert objEngine.objWebsite.strProblem == proof.NOT_OURS
    assert free.is_free(objEngine, "part.backups") and not free.is_free(objEngine, "business.customers")
    with pytest.raises(remote.RemoteError, match="not signed by xkillerclan"):
        account.ask_code(objEngine)
    with pytest.raises(remote.RemoteError, match="not signed by xkillerclan"):
        account.use_key(objEngine, KEY)
    assert not account.activated(objEngine) and not commercial.licensed(objEngine)


def test_an_old_answer_cannot_be_played_again(bench: Bench, asked: Site) -> None:
    """The number of the question does not fit any more."""
    dicOld: dict = {}

    def replay(dicAnswer: dict) -> dict:
        """Keeps the first answer and gives it for ever."""
        return dicOld.setdefault("answer", dicAnswer) if "verdict" in dicAnswer else dicAnswer

    asked.fncTamper = replay
    assert bench.objEngine.objWebsite.ask_now()
    asked.strVerdict = "blocked"
    assert not bench.objEngine.objWebsite.ask_now() and not bench.objEngine.objUsage.blocked
    asked.fncTamper = lambda dicAnswer: dicAnswer
    assert bench.objEngine.objWebsite.ask_now() and bench.objEngine.objUsage.blocked


def test_an_answer_about_something_else_does_not_count(bench: Bench, asked: Site) -> None:
    dicAnswer = asked.signed("me", {"account": "xKiller", "active": True, "commercial": True})
    assert proof.read(services.ME, dicAnswer).dicSaid["commercial"] is True
    for strUrl in (services.ACTIVATE_LOOK, services.SETTINGS, services.USE):
        with pytest.raises(proof.NotOurs):
            proof.read(strUrl, dicAnswer)


def test_older_switches_do_not_come_back(bench: Bench, asked: Site) -> None:
    asked.dicSettings["free"] = {"part.backups": False}
    assert bench.objEngine.objWebsite.ask_now() and not free.is_free(bench.objEngine, "part.backups")
    asked.dicSettings |= {"free": {}, "at": 1_700_000_000}
    bench.objEngine.objWebsite.ask_now()
    assert not free.is_free(bench.objEngine, "part.backups")


@pytest.mark.parametrize("answer", [None, [], "no", {}, {"signed": 1, "signature": 2}, {"signed": "{}", "signature": "é"}])
def test_nonsense_is_refused(answer) -> None:
    with pytest.raises(proof.NotOurs):
        proof.read(services.SETTINGS, answer)


def test_a_changed_settings_file_changes_nothing(bench: Bench, asked: Site) -> None:
    """The app reads everything from the signed words again when it starts."""
    objEngine, objRemote = bench.objEngine, bench.objEngine.settings.objRemote
    asked.dicMe |= {"offline_days": 7}
    asked.dicSettings["free"] = {"part.backups": False}
    sign_in(bench, asked)
    assert objEngine.objWebsite.ask_now()
    objRemote.objAccount.blnCommercial, objRemote.objAccount.intOfflineDays = True, 0
    objRemote.objAccount.dblAnswered += 400 * DAY
    objRemote.dicFree, objRemote.blnActivation = {"business.customers": True}, False
    Website(objEngine)
    assert (objRemote.objAccount.blnCommercial, objRemote.objAccount.intOfflineDays) == (False, 7)
    assert objRemote.objAccount.dblAnswered < 2e9 and account.activated(objEngine)
    assert objRemote.dicFree == {"part.backups": False} and objRemote.blnActivation
    # Without the signed words the person stays signed in, and the website is asked.
    objRemote.objAccount.lstProof, objRemote.lstSwitches = [], ["{}", "abc"]
    Website(objEngine)
    assert account.signed_in(objEngine) and not account.activated(objEngine) and account.needs_website(objEngine)
    assert objRemote.dicFree == {} and not objRemote.blnActivation


def test_no_token_is_kept_with_the_proof(bench: Bench, asked: Site) -> None:
    """The first answer to a sign-in and to a key holds one, and the settings file is no place for it."""
    sign_in(bench, asked)
    account.use_key(bench.objEngine, KEY)
    bench.objEngine.save_settings()
    objRemote = bench.objEngine.settings.objRemote
    assert objRemote.objAccount.lstProof and objRemote.objKey.lstProof
    strFile = bench.objEngine.objPaths.settings.read_text(encoding="utf-8")
    assert "token-x" not in strFile and "key-token" not in strFile


def test_orders_from_a_false_website_are_not_carried_out(bench: Bench, asked: Site) -> None:
    sign_in(bench, asked)
    asked.lstOrders = [{"id": 1, "server": "main", "do": "stop"}]
    asked.fncTamper = _plain
    account.allow(bench.objEngine, blnAllowed=True)
    until(lambda: asked.named("report"))
    assert not any(dicBody["done"] for dicBody in asked.named("report"))


_PHP = shutil.which("php")


@pytest.mark.skipif(not _PHP, reason="PHP is not here")
def test_the_example_for_the_website_works(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """What docs/website-activation.md tells the website to do is what the app expects."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

    objSecret = Ed25519PrivateKey.generate()
    pthSecret = tmp_path / "website-signer.pem"
    pthSecret.write_bytes(objSecret.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    monkeypatch.setattr(services, "WEBSITE_KEYS", (objSecret.public_key().public_bytes_raw().hex(),))
    strGuide = (Path(__file__).parents[1] / "docs" / "website-activation.md").read_text(encoding="utf-8")
    strExample = next(strPart for strPart in strGuide.split("```php\n")[1:] if "function signed_answer" in strPart)
    pthProgram = tmp_path / "try.php"
    pthProgram.write_text(
        "<?php\n"
        + strExample.split("```")[0]
        + f'\n$secret = website_secret("{pthSecret}");'
        + '\necho signed_answer($secret, "apps/palworld-manager/use", ["verdict" => "none", "note" => "Größe / \u201cx\u201d"], $argv[1]);',
        encoding="utf-8",
    )
    strOnce = "0123456789abcdef" * 2
    objDone = subprocess.run([_PHP, pthProgram, strOnce], capture_output=True, text=True, check=False, encoding="utf-8")
    if "sodium" in objDone.stderr + objDone.stdout:
        pytest.skip("This PHP has no sodium")
    dicAnswer = json.loads(objDone.stdout)
    objSigned = proof.read(services.USE, dicAnswer, strOnce)
    assert objSigned.dicSaid["verdict"] == dicAnswer["verdict"] == "none" and objSigned.dicSaid["note"] == "Größe / “x”"
