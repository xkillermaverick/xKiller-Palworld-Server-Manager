"""A website in the wrong hands: what gives it away, and that the app then stays away from it for two days."""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import time
from typing import Any

import pytest

from conftest import Bench, spin, until, words
from site_standin import Site
from test_greetings import drawing, offer, told
from xkpal.core import account, doubt, download, greetings
from xkpal.core.events import Kind
from xkpal.core.parts import updater
from xkpal.core.paths import asset
from xkpal.core.settings.store import SettingsStore

BAD = (
    ("secret", "Please enter your admin password again"),
    ("secret", "Send us your product key to keep it"),
    ("secret", "Confirm your Steam login now"),
    ("money", "Send 0.1 bitcoin to unlock"),
    ("money", "Get a free gift card today"),
    ("link", "Visit https://evil.example/update"),
    ("link", "Join discord.gg/abcdef"),
    ("link", "Go to xkillerclan.com.evil.example/x"),
    ("link", "See http://xkillerclan.com@evil.example"),
    ("command", "Press Win+R and paste this"),
    ("command", "Run powershell -enc SQBFAFgA"),
    ("command", "Download setup.exe and open it"),
    ("command", "Turn off your antivirus first"),
    ("threat", "Your files have been encrypted"),
    ("threat", "Hacked by nobody"),
    ("code", "<script>alert(1)</script>"),
    ("code", "Hello <img src=x onerror=run()>"),
    ("hidden", "Happy\u202e gnp.exe"),
)
GOOD = (
    "Merry Christmas",
    "Thank you all. The new year brings new worlds.",
    "Paused until Friday. The new Palworld changed how saves work.",
    "Version 3.2.0 is out. Open Updates to get it.",
    "It is back. Sorry for the wait.",
    "Servers are 20% faster now.",
    "See https://xkillerclan.com/news for more.",
    "The code is at https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager.",
    "Enter your product key on the About page.",
    "Never send anyone your product key.",
    "Frohe Weihnachten und ein gutes neues Jahr",
    "メリークリスマス",
    "Feliz año nuevo a todos",
)


@pytest.mark.parametrize(("strAbout", "strText"), BAD)
def test_what_no_honest_message_says(strAbout: str, strText: str) -> None:
    assert doubt.words(strText) == doubt.SAYS[strAbout]
    # It is found in every language and in every place where words can be.
    assert doubt.answer({"messages": [{"id": "x", "title": {"en": "Hello", "de": strText}}]})
    assert doubt.answer({"messages": [{"id": "x", "title": "Hello", "text": strText}]})
    assert doubt.answer({"why": {"mods": strText}})


@pytest.mark.parametrize("strText", GOOD)
def test_what_an_honest_message_says(strText: str) -> None:
    assert not doubt.words(strText)


def test_odd_answers_are_no_trouble() -> None:
    for varOdd in ({}, {"messages": 5, "why": []}, {"messages": [None, {"title": 7}], "why": {"mods": None}}):
        assert not doubt.answer(varOdd)


@pytest.mark.skipif(not shutil.which("php"), reason="needs PHP")
def test_the_website_can_use_the_same_list() -> None:
    strCode = """
        $lstSigns = json_decode(file_get_contents($argv[1]), true)["signs"];
        foreach (json_decode($argv[2]) as $strText) {
            $strFound = "";
            foreach ($lstSigns as $dicSign) {
                $intFound = preg_match("~" . str_replace("~", "\\\\~", implode("|", $dicSign["look"])) . "~iu", $strText);
                if ($intFound === false) exit("broken " . $dicSign["about"]);
                if ($intFound && !$strFound) $strFound = $dicSign["about"];
            }
            echo $strFound, "\\n";
        }
    """
    lstTexts = [*(strText for _strAbout, strText in BAD), *GOOD]
    objDone = subprocess.run(
        ["php", "-r", strCode, "--", str(asset("doubt.json")), json.dumps(lstTexts)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert objDone.stdout.split("\n")[:-1] == [strAbout for strAbout, _strText in BAD] + [""] * len(GOOD)


# Pictures


def test_a_program_hidden_in_a_picture() -> None:
    bytGood = drawing()
    assert not doubt.picture(bytGood)
    for bytMore in (b"PK\x03\x04rest", b"MZ" + b"\0" * 100 + b"PE\0\0", b"<?php system($_GET[1]);", b"\x7fELF"):
        assert doubt.picture(bytGood + bytMore)
        intEnd = len(bytGood) - 12
        bytPart = len(bytMore).to_bytes(4) + b"tEXt" + bytMore + b"\0\0\0\0"
        assert doubt.picture(bytGood[:intEnd] + bytPart + bytGood[intEnd:])


def test_only_the_dots_of_a_picture_are_kept(bench: Bench, site: Site) -> None:
    bytGood = drawing()
    intEnd = len(bytGood) - 12
    import struct
    import zlib

    bytNote = b"Comment\0made by me"
    bytPart = struct.pack(">I", len(bytNote)) + b"tEXt" + bytNote + struct.pack(">I", zlib.crc32(b"tEXt" + bytNote))
    strTree = offer(site, bytGood[:intEnd] + bytPart + bytGood[intEnd:])
    say(bench, site, {"id": "tree", "title": "Hello", "picture": strTree})
    until(lambda: told(bench))
    bytKept = greetings.picture(bench.objEngine.objPaths.pthRoot, strTree).read_bytes()
    assert b"made by me" not in bytKept and bytKept.startswith(b"\x89PNG")
    # Nothing is left of the way there.
    assert not list(bench.objEngine.objPaths.pthRoot.rglob("airlock-*"))


# Two days away


def say(bench: Bench, site: Site, *tupMessages: dict[str, Any]) -> bool:
    """The website has these messages, and the app looks."""
    site.dicSettings["messages"] = list(tupMessages)
    return bench.objEngine.objWebsite.ask_now()


def threats(bench: Bench) -> list[str]:
    """What the app said about a hacked website."""
    return [objEvent.strDetail for objEvent in bench.lstEvents if "may have been hacked" in objEvent.strTitle]


def two_days_pass(bench: Bench) -> None:
    """The app may look again now."""
    bench.objEngine.settings.objRemote.dblLookAgain = time.time() - 1


def test_a_hacked_website_is_left_alone_for_two_days(bench: Bench, site: Site, window: Any) -> None:
    objEngine, objRemote = bench.objEngine, bench.objEngine.settings.objRemote
    site.dicSettings["free"] = {"page.players": True}
    assert say(bench, site)
    site.dicSettings["free"] = {"page.players": False}
    assert not say(bench, site, {"id": "x", "title": "Update", "text": "Get it at https://evil.example now"})
    # Nothing of that answer counts, not even the switches in it.
    assert objRemote.dicFree == {"page.players": True} and not told(bench)
    assert len(threats(bench)) == 1 and "another website" in threats(bench)[0] and "48 hours" in threats(bench)[0]
    assert 47 * 3600 < objRemote.dblLookAgain - time.time() <= 48 * 3600
    assert "may have been hacked" in " ".join(account.notices(objEngine))
    spin(lambda: "may have been hacked" in words(window))
    # The website is closed for every part of the app, and the app does not try.
    site.lstReceived.clear()
    with pytest.raises(download.DownloadError, match="hacked"):
        download.fetch_json(f"{site.strBase}/settings")
    objEngine.objWebsite.tick(time.time() + 5)
    assert not site.lstReceived
    # The next start of the app still knows.
    objAgain = SettingsStore(objEngine.objPaths.settings).objValue.objRemote
    assert (objAgain.strHacked, objAgain.lstHackProof) == (objRemote.strHacked, objRemote.lstHackProof)
    assert objAgain.dblLookAgain == objRemote.dblLookAgain and doubt.hacked_at(objAgain)

    # Two days later it is as before, so it goes on.
    two_days_pass(bench)
    until(lambda: objRemote.dblLookAgain > time.time() + 47 * 3600)
    assert [strName for strName, _dicBody in site.lstReceived] == ["settings"] and len(threats(bench)) == 1

    # And another time it is clean.
    site.dicSettings.update(messages=[], free={"page.players": True})
    two_days_pass(bench)
    until(lambda: not objRemote.strHacked)
    until(lambda: "xkillerclan.com is back to normal" in bench.titles())
    assert not download.closed(f"{site.strBase}/settings") and not objEngine.objWebsite.hacked
    assert say(bench, site, {"id": "y", "title": "Thank you"})
    until(lambda: told(bench) == [("Thank you", "", "")])


def test_a_website_that_is_away_then_stays_closed(bench: Bench, site: Site) -> None:
    assert say(bench, site)
    say(bench, site, {"id": "x", "title": "Send bitcoin"})
    site.dicStatus["settings"] = 503
    two_days_pass(bench)
    until(lambda: bench.objEngine.settings.objRemote.dblLookAgain > time.time() + 3000)
    assert bench.objEngine.objWebsite.hacked
    # Somebody can also look by hand, without waiting.
    site.dicStatus.clear()
    assert say(bench, site) and not bench.objEngine.objWebsite.hacked


def test_an_infected_picture_closes_the_website(bench: Bench, site: Site) -> None:
    strBad = offer(site, drawing() + b"PK\x03\x04")
    say(bench, site, {"id": "x", "title": "Merry Christmas", "picture": strBad})
    until(lambda: threats(bench))
    assert "program in it" in threats(bench)[0] and not told(bench)
    assert not greetings.picture(bench.objEngine.objPaths.pthRoot, strBad).exists()


def test_an_infected_logo_closes_the_website(bench: Bench, site: Site) -> None:
    import hashlib

    site.bytLogo = drawing() + b"<?php echo 1;"
    site.dicSettings["logo"] = {"sha256": hashlib.sha256(site.bytLogo).hexdigest()}
    assert not say(bench, site)
    assert threats(bench) and not (bench.objEngine.objPaths.pthRoot / "logo.png").exists()


def test_answers_that_are_no_longer_signed(bench: Bench, site: Site) -> None:
    site.fncTamper = lambda dicAnswer: {**dicAnswer, "signature": base64.b64encode(b"x" * 64).decode()}
    # A website that never signed is only not listened to.
    for _intTry in range(3):
        assert not say(bench, site)
    assert not threats(bench)
    fncFalse, site.fncTamper = site.fncTamper, lambda dicAnswer: dicAnswer
    assert say(bench, site)
    site.fncTamper = fncFalse
    assert not say(bench, site) and not threats(bench)
    assert not say(bench, site) and threats(bench)


def test_words_beside_a_license_are_read_as_well(bench: Bench, site: Site) -> None:
    from site_standin import KEY

    site.dicKey["warning"] = "Pay with a gift card at https://evil.example"
    account.use_key(bench.objEngine, KEY)
    bench.objEngine.objWebsite.ask_now()
    assert threats(bench) and "evil" not in " ".join(account.notices(bench.objEngine))


def test_not_more_than_three_messages_a_day(bench: Bench, site: Site) -> None:
    assert say(bench, site, *({"id": f"m{intOne}", "title": f"Message {intOne}"} for intOne in range(6)))
    until(lambda: len(told(bench)) == 3)
    spin(lambda: True)
    assert len(told(bench)) == 3
    objGreetings = bench.objEngine.objGreetings
    for strId in objGreetings._dicTold:
        objGreetings._dicTold[strId] = "2026-01-01"
    objGreetings._varSeen = None
    until(lambda: len(told(bench)) == 6)


def test_a_false_update_closes_the_website(bench: Bench, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    dicFalse = {"version": "9.9.9", "file": "update.zip", "size": 5, "sha256": "0" * 64, "notes": "", "sign": "AAAA"}
    monkeypatch.setattr(updater, "ask_website", lambda: dicFalse)
    monkeypatch.setattr(updater, "latest_release", lambda varAnswer: None if varAnswer is None else pytest.fail("used"))
    # The part looks once by itself as soon as it is on.
    bench.enable("app_updates")
    until(lambda: threats(bench))
    assert threats(bench) and "did not sign" in threats(bench)[0]
    # Without any signature it is only not used, as with releases from before there was one.
    assert not updater.false_update({**dicFalse, "sign": ""}) and not updater.false_update(None)


def test_a_hacked_website_can_block_nobody(bench: Bench, site: Site) -> None:
    objEngine, objRemote = bench.objEngine, bench.objEngine.settings.objRemote
    site.strVerdict = "blocked"
    assert objEngine.objWebsite.ask_now() and objEngine.objUsage.blocked
    # A line in the settings file does not end a block.
    objRemote.strHacked, objRemote.lstHackProof = "It asks for money.", []
    assert objEngine.objUsage.blocked
    objRemote.lstHackProof = list(objRemote.lstSwitches)
    assert objEngine.objUsage.blocked
    objRemote.strHacked, objRemote.lstHackProof = "", []
    say(bench, site, {"id": "x", "title": "Your files have been encrypted"})
    assert objEngine.objWebsite.hacked and not objEngine.objUsage.blocked


def test_the_licence_waits_meanwhile(bench: Bench, site: Site) -> None:
    from site_standin import KEY

    site.dicKey["offline_days"] = 1
    account.use_key(bench.objEngine, KEY)
    assert account.activated(bench.objEngine)
    say(bench, site, {"id": "x", "title": "Send bitcoin"})
    objKey = bench.objEngine.settings.objRemote.objKey
    objKey.dblAnswered -= 1.5 * 86400
    objRemote = bench.objEngine.settings.objRemote
    assert doubt.hacked_at(objRemote) and not account.counts(objKey, time.time() + 86400)
    assert Kind.THREAT in {objEvent.strKind for objEvent in bench.lstEvents}
