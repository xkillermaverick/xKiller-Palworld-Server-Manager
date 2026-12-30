"""Alerts to other services, which are recognized by the address that is pasted."""

from __future__ import annotations

import json

import pytest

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
