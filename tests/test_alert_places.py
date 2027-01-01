"""Alerts to other services, which are recognized by the address that is pasted."""

from __future__ import annotations

import json

import pytest

from xkpal.core.business import signed
from xkpal.core.events import Event, Level
from xkpal.core.parts import notify

TOLD = Event("server.crashed", "The server crashed", "Exit code 3", Level.ERROR)
TEXT = {"msgtype": "text", "text": {"content": "The server crashed\nExit code 3"}}


@pytest.mark.parametrize(
    ("strAddress", "dicWanted"),
    [
        ("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=1", TEXT),
        ("https://oapi.dingtalk.com/robot/send?access_token=1", TEXT),
        ("https://api.day.app/myKey", {"title": "The server crashed", "body": "Exit code 3", "level": "timeSensitive"}),
        (
            "http://192.168.1.5:8070/message?token=A1",
            {"title": "The server crashed", "message": "Exit code 3", "priority": 8},
        ),
    ],
)
def test_a_known_service_gets_its_own_form(bench, monkeypatch, strAddress, dicWanted) -> None:
    """Each one wants the message under other names."""
    lstSent = []
    monkeypatch.setattr(notify, "_post", lambda *tupMore: lstSent.append(tupMore) or "{}")
    bench.objEngine.objSecrets.set("webhook_url", strAddress)
    notify.send_webhook(bench.objEngine, TOLD)
    assert lstSent[0][0] == strAddress and json.loads(lstSent[0][1]) == dicWanted


@pytest.mark.parametrize("strAddress", ["https://home.example/api/webhook/pal", "https://example.com/message"])
def test_every_other_place_gets_everything(bench, monkeypatch, strAddress) -> None:
    """Home Assistant and own programs read the names of this app."""
    lstSent = []
    monkeypatch.setattr(notify, "_post", lambda *tupMore: lstSent.append(tupMore) or "ok")
    bench.objEngine.objSecrets.set("webhook_url", strAddress)
    notify.send_webhook(bench.objEngine, TOLD)
    assert json.loads(lstSent[0][1])["kind"] == "server.crashed"


def test_a_refusal_behind_a_friendly_answer_is_told(bench, monkeypatch) -> None:
    """WeCom and DingTalk say "fine" and write the problem into the answer."""
    bench.objEngine.objSecrets.set("webhook_url", "https://oapi.dingtalk.com/robot/send?access_token=1")
    monkeypatch.setattr(notify, "_post", lambda *_tupMore: '{"errcode": 310000, "errmsg": "keywords not in content"}')
    with pytest.raises(notify.AlertError, match="keywords not in content"):
        notify.send_webhook(bench.objEngine, TOLD)
    monkeypatch.setattr(notify, "_post", lambda *_tupMore: '{"errcode": 0, "errmsg": "ok"}')
    notify.send_webhook(bench.objEngine, TOLD)


def test_messages_have_a_language_of_their_own(bench, monkeypatch) -> None:
    """People read the chosen language. A program that takes the JSON always reads English."""
    lstSent = []
    monkeypatch.setattr(notify, "_post", lambda *tupMore: lstSent.append(json.loads(tupMore[1])) or "{}")
    objOptions = bench.objEngine.settings.objInterface
    bench.objEngine.objSecrets.set("discord_webhook", "https://discord.com/api/webhooks/1/x")
    bench.objEngine.objSecrets.set("webhook_url", "https://home.example/api/webhook/pal")
    objOptions.strLanguage, objOptions.strTold = "en", "de"
    notify._send(bench.objEngine, "discord", TOLD)
    notify._send(bench.objEngine, "webhook", TOLD)
    assert lstSent[0]["embeds"][0]["title"] == "Der Server ist abgestürzt"
    bench.objEngine.announce_event("server.crashed", "The server crashed")
    notify._send(bench.objEngine, "discord", TOLD)
    assert lstSent.pop()["embeds"][0]["footer"]["text"] == f"Siegel {bench.objEngine.objEventFile.witness}"
    assert lstSent[1]["title"] == "The server crashed"
    assert bench.objEngine.told("Restarting the server in 5 minutes") != "Restarting the server in 5 minutes"
    objOptions.strTold = "app"
    assert bench.objEngine.told("The server crashed") == "The server crashed"
    objOptions.strLanguage = "ja"
    assert bench.objEngine.told("The server crashed") == "サーバーがクラッシュしました"


def test_a_message_can_be_signed(bench, monkeypatch) -> None:
    """The other side checks it the same way as this app checks a shop. A key that is too short is refused in words."""
    lstSent = []
    monkeypatch.setattr(notify, "_post", lambda *tupMore: lstSent.append(tupMore) or "ok")
    bench.objEngine.objSecrets.set("webhook_url", "https://example.com/pal")
    notify.send_webhook(bench.objEngine, TOLD)
    assert signed.HEADER not in lstSent[0][2] and json.loads(lstSent[0][1])["server"] == bench.objEngine.server_name
    strKey = "a-key-that-is-long-enough"
    bench.objEngine.objSecrets.set("webhook_key", strKey)
    notify.send_webhook(bench.objEngine, TOLD)
    signed.Checker().check(strKey, lstSent[1][2][signed.HEADER], lstSent[1][1])
    bench.objEngine.objSecrets.set("webhook_key", "short")
    with pytest.raises(notify.AlertError, match="at least 16"):
        notify.send_webhook(bench.objEngine, TOLD)


def test_a_pause_is_an_event_of_its_own(bench) -> None:
    """Both directions, with the reason."""
    bench.objEngine.hold("Not paid.")
    bench.objEngine.hold("", blnStart=False)
    lstTold = [(objOne.strKind, objOne.strTitle, objOne.strDetail) for objOne in bench.objEngine.objHistory.recent()]
    assert ("server.paused", "Server paused", "Not paid.") in lstTold and ("server.paused", "Server resumed", "") in lstTold


def test_own_words_and_no_sound(bench, monkeypatch) -> None:
    """Only for the kind that was chosen, and each service says "no sound" in its own way."""
    lstSent = []
    monkeypatch.setattr(notify, "_post", lambda *tupMore: lstSent.append(json.loads(tupMore[1])) or "{}")
    monkeypatch.setattr(
        notify.telegram, "ask", lambda _strToken, _strWhat, dicMessage: lstSent.append(dicMessage) or {"ok": True}
    )
    objOptions = bench.objEngine.settings.objNotifications
    objOptions.dicWords, objOptions.lstSilent = {"server.crashed": "Uh oh, {server}: {message}"}, ["server.crashed"]
    objOptions.objTelegram.strChat = "5"
    for strName, strValue in (
        ("discord_webhook", "https://discord.com/api/webhooks/1/x"),
        ("webhook_url", "http://192.168.1.5:8070/message?token=A1"),
        ("ntfy_topic", "topic"),
        ("pushover_token", "a"),
        ("pushover_user", "b"),
        ("telegram_token", "1:a"),
    ):
        bench.objEngine.objSecrets.set(strName, strValue)
    strWanted = f"Uh oh, {bench.objEngine.server_name}: The server crashed"
    for strPlace in ("discord", "webhook", "ntfy", "pushover", "telegram"):
        notify._send(bench.objEngine, strPlace, TOLD)
    dicDiscord, dicGotify, dicNtfy, dicPush, dicTelegram = lstSent
    assert dicDiscord["embeds"][0]["title"] == dicGotify["title"] == dicNtfy["title"] == dicPush["title"] == strWanted
    assert (dicDiscord["flags"], dicGotify["priority"], dicNtfy["priority"], dicPush["priority"]) == (4096, 1, 2, -1)
    assert dicTelegram["text"].startswith(strWanted) and dicTelegram["disable_notification"] is True
    lstSent.clear()
    notify._send(bench.objEngine, "discord", Event("server.started", "The server started"))
    assert lstSent[0]["embeds"][0]["title"] == "The server started" and "flags" not in lstSent[0]


def test_the_words_are_typed_on_the_page(window) -> None:
    """One kind at a time. An empty line brings the usual words back."""
    window.open("alerts")
    frmPage, objOptions = window.page, window.objEngine.settings.objNotifications
    frmPage.cboKind.setCurrentIndex(frmPage.cboKind.findData("server.started"))
    frmPage.txtWords.setText("  We are back  ")
    frmPage.txtWords.editingFinished.emit()
    frmPage.chkSound.setChecked(False)
    frmPage.cboKind.setCurrentIndex(0)
    assert frmPage.txtWords.text() == "" and frmPage.chkSound.isChecked()
    assert objOptions.dicWords == {"server.started": "We are back"} and objOptions.lstSilent == ["server.started"]
    frmPage.cboKind.setCurrentIndex(frmPage.cboKind.findData("server.started"))
    assert frmPage.txtWords.text() == "We are back" and not frmPage.chkSound.isChecked()
    frmPage.txtWords.setText("")
    frmPage.txtWords.editingFinished.emit()
    frmPage.chkSound.setChecked(True)
    assert objOptions.dicWords == {} and objOptions.lstSilent == []
