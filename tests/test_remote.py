"""Remote control against a stand-in website, following the agreement word for word."""

from __future__ import annotations

import json
import time

import pytest

from conftest import Bench, until
from site_standin import KEY, TOKEN, Site
from xkpal import services
from xkpal.core import remote as talk
from xkpal.core import vault
from xkpal.core.parts import remote


def connect(bench: Bench, site: Site) -> None:
    remote.allow(bench.engine, remote.activate(bench.engine, KEY))
    until(lambda: site.named("report"))


def results(site: Site) -> dict[int, dict]:
    return {item["id"]: item for body in site.named("report") for item in body["done"]}


@pytest.mark.parametrize("typed", [KEY, KEY.lower(), KEY.replace("-", ""), " 7kq2m xh4pd 9rtwa c6vbn e3fgj "])
def test_key_can_be_typed_loosely(typed: str) -> None:
    assert talk.tidy_key(typed) == KEY


def test_addresses_are_the_agreed_ones() -> None:
    base = "https://xkillerclan.com/api/apps/palworld-manager"
    assert (f"{base}/activate", f"{base}/report", f"{base}/leave") == (services.ACTIVATE, services.REPORT, services.LEAVE)


@pytest.mark.parametrize(
    ("status", "words"),
    [(404, "not right"), (409, "another computer"), (410, "taken back"), (429, "Wait a while"), (500, "500")],
)
def test_refused_keys_say_why(bench: Bench, site: Site, status: int, words: str) -> None:
    site.status["activate"] = status
    with pytest.raises(talk.RemoteError, match=words):
        remote.activate(bench.engine, KEY)


def test_nothing_is_sent_without_a_yes(bench: Bench, site: Site) -> None:
    made = remote.activate(bench.engine, KEY)
    assert TOKEN not in repr(made)
    sent = site.named("activate")[0]
    assert set(sent) == {"key", "machine", "computer", "version"}
    assert sent["key"] == KEY
    time.sleep(1)
    assert not site.named("report")
    remote.refuse(made)
    assert site.named("leave") == [{"token": TOKEN}]
    assert not vault.get(remote.machine(bench.engine))


def test_reports_say_only_what_was_agreed(bench: Bench, site: Site) -> None:
    connect(bench, site)
    body = site.named("report")[0]
    assert set(body) == {"token", "version", "servers", "done"}
    (server,) = body["servers"]
    assert set(server) == {"id", "name", "state", "players", "players_max", "build"}
    assert server["state"] == "down"
    assert server["id"] == "main"


def test_orders_are_done_once_and_answered(bench: Bench, site: Site) -> None:
    site.orders = [
        {"id": 1, "server": "main", "do": "start", "text": ""},
        {"id": 2, "server": "main", "do": "announce", "text": "Restart\nsoon " + "x" * 400},
        {"id": 3, "server": "main", "do": "save", "text": ""},
        {"id": 4, "server": "main", "do": "backup", "text": ""},
        {"id": 5, "server": "main", "do": "format C:", "text": ""},
        {"id": 6, "server": "other", "do": "stop", "text": ""},
    ]
    bench.engine.settings.remote.warn_minutes = 0
    connect(bench, site)
    until(lambda: len(results(site)) == 6, 60)
    done = results(site)
    assert [done[number]["ok"] for number in range(1, 7)][3:] == [True, False, False]
    assert done[1]["ok"]
    said = (bench.root / "said.txt").read_text().splitlines() if (bench.root / "said.txt").exists() else []
    # The website keeps sending the same orders; nothing may happen a second time.
    count = len(site.named("report"))
    until(lambda: len(site.named("report")) >= count + 2, 30)
    again = (bench.root / "said.txt").read_text().splitlines() if (bench.root / "said.txt").exists() else []
    assert again == said
    assert all(len(line) <= 200 for line in said)
    assert bench.titles().count("Website: backed up") == 1


def test_stop_and_restart(bench: Bench, site: Site) -> None:
    bench.engine.settings.remote.warn_minutes = 0
    bench.up()
    pid = bench.engine.process.find().pid
    site.orders = [{"id": 10, "server": "main", "do": "restart", "text": ""}]
    connect(bench, site)
    until(lambda: 10 in results(site), 60)
    assert results(site)[10] == {"id": 10, "ok": True, "text": "Restarted"}
    assert bench.engine.process.find().pid != pid
    site.orders = [{"id": 11, "server": "main", "do": "stop", "text": ""}]
    until(lambda: 11 in results(site), 60)
    assert bench.engine.process.find() is None


def test_results_are_kept_until_the_website_has_them(bench: Bench, site: Site) -> None:
    site.orders = [{"id": 20, "server": "main", "do": "backup", "text": ""}]
    connect(bench, site)
    site.status["report"] = 500
    until(lambda: 20 in results(site), 40)
    runtime = bench.engine.features.get("remote")
    until(lambda: not runtime.connected)
    assert runtime._unsent == [20]
    saved = json.loads((bench.engine.paths.root / "remote-orders.json").read_text())
    assert "20" in saved
    site.status.clear()
    runtime._report()
    assert runtime._unsent == []


def test_a_removed_key_turns_it_off(bench: Bench, site: Site) -> None:
    connect(bench, site)
    site.status["report"] = 401
    until(lambda: not bench.engine.settings.features["remote"])
    until(lambda: "Remote control ended" in bench.titles())
    assert not vault.get(remote.machine(bench.engine))
    assert not bench.engine.settings.remote.account
    assert "removed" in bench.engine.settings.remote.ended


def test_disconnect_tells_the_website(bench: Bench, site: Site) -> None:
    connect(bench, site)
    assert remote.disconnect(bench.engine)
    assert site.named("leave") == [{"token": TOKEN}]
    assert not vault.get(remote.machine(bench.engine))
    until(lambda: bench.engine.features.get("remote") is None)
    count = len(site.named("report"))
    time.sleep(6)
    assert len(site.named("report")) == count


def test_secrets_never_leave_or_get_written(bench: Bench, site: Site) -> None:
    bench.engine.settings.remote.warn_minutes = 0
    bench.up()
    site.orders = [{"id": 30, "server": "main", "do": "backup", "text": ""}]
    connect(bench, site)
    until(lambda: 30 in results(site), 40)
    password = bench.engine.world.connection().password
    sent = json.dumps([body for _, body in site.received])
    for secret in (password, "203.0.113.9", str(bench.root), str(bench.engine.paths.root)):
        assert secret not in sent
    for path in bench.engine.paths.root.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert TOKEN.encode() not in data, path
            assert KEY.encode() not in data, path


@pytest.mark.parametrize(
    "message", [r"C:\Games\Pal is missing", r"\\pc\share is gone", "No route to 10.0.0.4", "/srv/pal is missing"]
)
def test_results_hide_folders_and_addresses(bench: Bench, message: str) -> None:
    assert "app on the server PC" in remote.Remote(bench.engine).clean(message)


def test_redirects_and_unknown_certificates_are_refused(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    site.status["report"] = 302
    with pytest.raises(talk.RemoteError, match="302"):
        talk.report(TOKEN, [], [])
    assert len(site.received) == 1
    monkeypatch.setattr(talk, "_opener", talk.urllib.request.build_opener(talk._NoRedirects))
    with pytest.raises(talk.RemoteError, match="not answering"):
        talk.report(TOKEN, [], [])
    monkeypatch.setattr(services, "REPORT", "http://localhost/report")
    with pytest.raises(talk.RemoteError, match="secure"):
        talk.report(TOKEN, [], [])
    assert len(site.received) == 1


def test_waits_longer_each_time(bench: Bench, site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = remote.Remote(bench.engine)
    pauses: list[float] = []

    def pause(seconds: float) -> None:
        pauses.append(seconds)
        if len(pauses) == 7:
            runtime._halt.set()

    site.status["report"] = 503
    monkeypatch.setattr(runtime, "_pause", pause)
    runtime._run()
    assert pauses == [20, 40, 80, 160, 300, 300, 300]
