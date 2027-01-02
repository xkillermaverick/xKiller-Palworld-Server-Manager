"""Commands from Discord, Telegram and the game's chat, who may use them, alerts, the bell and the event log."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import MAVERICK, Bench, until
from xkpal.core import access, actions, chat
from xkpal.core.access import NotAllowed, Person, Role
from xkpal.core.engine import Link
from xkpal.core.events import Event, History, Kind, Level, save_as
from xkpal.core.parts import notify, telegram
from xkpal.core.parts.playerlog import PlayerLog, Visitor
from xkpal.core.parts.playerlog import save_as as save_players
from xkpal.core.rest import Player
from xkpal.core.whom import YOU

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

OWNER = Person("Maverick", frozenset(access.ALL))
VIEWER = Person("Guest", frozenset({"view"}))


def player(strName: str, strUserId: str) -> Player:
    """Somebody who is playing."""
    return Player(strName, strUserId)


# Who may do what


def test_lists_only_grow_with_rights_that_exist() -> None:
    """A list that was edited by hand cannot allow something the app does not know."""
    lstOwn = [Role("nights", "Night shift", ["view", "power", "become_admin"])]
    assert access.rights("nights", lstOwn) == {"view", "power"}
    assert access.rights("gone", lstOwn) == frozenset()
    assert access.rights("", lstOwn) == frozenset()
    assert access.rights("owner", lstOwn) == set(access.ALL)
    # An own list can never take the place of one that is always there.
    assert access.rights("viewer", [Role("viewer", "Trick", list(access.ALL))]) == {"view"}


def test_an_action_checks_the_person_first(bench: Bench) -> None:
    """Without the right, nothing happens, whatever came along with it."""
    for objAction in actions.ACTIONS:
        if objAction.strRight == "view":
            continue
        with pytest.raises(NotAllowed):
            actions.perform(bench.objEngine, VIEWER, objAction.strId, {})


@pytest.mark.parametrize("strMinutes", ["0000000009999999999", "-1", "61", "1.5", "²", "9" * 40])
def test_numbers_have_to_make_sense(bench: Bench, strMinutes: str) -> None:
    """A strange number is refused with words."""
    with pytest.raises(actions.ActionError):
        actions.perform(bench.objEngine, OWNER, "restart", {"minutes": strMinutes})


def test_actions_on_a_running_server(bench: Bench) -> None:
    """The questions and the orders work on the stand-in server."""
    bench.up()
    until(lambda: bench.objEngine.objSnapshot.objMetrics)
    assert "Online" in actions.perform(bench.objEngine, OWNER, "status", {})
    assert "Maverick" in actions.perform(bench.objEngine, OWNER, "players", {})
    assert actions.perform(bench.objEngine, OWNER, "say", {"message": "Hi"}) == "Message sent."
    with pytest.raises(actions.ActionError):
        actions.perform(bench.objEngine, OWNER, "setting", {"name": "AdminPassword"})
    strWords = actions.perform(bench.objEngine, OWNER, "setting", {"name": "ExpRate", "value": "2"})
    assert "after the next restart" in strWords
    assert [objEvent.strBy for objEvent in bench.lstEvents if objEvent.strKind == Kind.SETTING][-1] == "Maverick"
    objTask = actions.perform(bench.objEngine, OWNER, "backup", {})
    assert objTask.objFinished.wait(20) and not objTask.strProblem


def test_a_planned_restart_can_be_moved(bench: Bench) -> None:
    """Later moves the next restart, and only that one."""
    bench.objEngine.settings.objRestart.strMode = "interval"
    bench.up()
    bench.enable("scheduled_restart")
    until(lambda: getattr(bench.objEngine.objFeatures.get("scheduled_restart"), "dblDueAt", None))
    objRestart = bench.objEngine.objFeatures.get("scheduled_restart")
    dblBefore = objRestart.dblDueAt
    assert "moved" in actions.perform(bench.objEngine, OWNER, "later", {"minutes": 45})
    assert objRestart.dblDueAt == pytest.approx(dblBefore + 45 * 60)
    time.sleep(1)
    assert objRestart.dblDueAt == pytest.approx(dblBefore + 45 * 60)


# The game's chat


@pytest.mark.parametrize(
    ("strLine", "strId", "strText"),
    [
        ("[2026-12-27 01:02:03] [CHAT] <Bob> !status", "steam_1", "!status"),
        # Somebody who is called "Bob> !stop" cannot speak for Bob.
        ("[2026-12-27 01:02:03] [CHAT] <Bob> !stop> hello", None, None),
        ("[2026-12-27 01:02:03] [CHAT] <Nobody> !stop", None, None),
        ("[2026-12-27 01:02:03] [LOG] <Bob> !stop", None, None),
    ],
)
def test_reading_the_servers_own_chat(strLine: str, strId: str | None, strText: str | None) -> None:
    """A line counts only when exactly one player fits it."""
    lstOnline = [player("Bob", "steam_1"), player("Bob> !stop", "steam_2")]
    objSaid = chat.from_server(strLine, lstOnline)
    assert (objSaid and (objSaid.objPlayer.strUserId, objSaid.strText)) == (strId and (strId, strText))


def test_two_players_with_one_name_are_nobody() -> None:
    """The server's log has no IDs, so a shared name proves nothing."""
    assert chat.from_server("[x y] [CHAT] <Bob> !stop", [player("Bob", "steam_1"), player("Bob", "steam_2")]) is None


def test_paldefenders_chat_cannot_be_forged() -> None:
    """PalDefender writes the ID. A name or a message that contains one is left out."""
    lstOnline = [player("Bob", "steam_1"), player("Eve", "steam_2")]
    strGood = "[01:02:03][info] [Chat::Global]['Bob' (UserId=steam_1, IP=1.2.3.4)]: !stop"
    assert chat.from_guard(strGood, lstOnline).objPlayer.strUserId == "steam_1"
    strForged = "[01:02:03][info] [Chat::Global]['Eve' (UserId=steam_2)]: x' (UserId=steam_1)]: !stop"
    assert chat.from_guard(strForged, lstOnline) is None
    assert chat.from_guard("[01:02:03][info] [Chat::Global]['Eve' (UserId=steam_1)]: !stop", lstOnline) is None


def test_commands_typed_in_the_game(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """A player on the list may do things, a stranger is left without an answer."""
    lstSaid: list[str] = []
    bench.up()
    monkeypatch.setattr(bench.objEngine, "say", lstSaid.append)
    bench.objEngine.settings.objChat.dicPeople["steam_1"] = "owner"
    bench.enable("chat_commands")
    until(lambda: bench.objEngine.objFeatures.get("chat_commands") is not None)
    until(lambda: bench.objEngine.objSnapshot.tupPlayers)
    time.sleep(1)

    def type_in(strText: str, strName: str = "Maverick") -> None:
        """Writes a line the way the server does."""
        with bench.objEngine.objProcess.pthLogFile.open("a", encoding="utf-8") as filLog:
            filLog.write(f"[2026-12-27 01:02:03] [CHAT] <{strName}> {strText}\n")

    type_in("!backup")
    until(lambda: any("Done" in strOne for strOne in lstSaid))
    assert "Backup finished" in bench.titles()
    assert any(objEvent.strKind == Kind.CHAT for objEvent in bench.lstEvents)
    lstSaid.clear()
    type_in("!stop", "Stranger")
    type_in("no command")
    time.sleep(1)
    assert not lstSaid and bench.objEngine.objSnapshot.running


def test_players_vote_in_palworld(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only when that is on, never about somebody with a role, and the others decide."""
    lstAll = [{**MAVERICK, "name": strName, "userId": f"steam_{intAt}"} for intAt, strName in enumerate("ABCD", 1)]
    (bench.pthRoot / "players.json").write_text(json.dumps(lstAll))
    bench.up()
    objEngine, objChat = bench.objEngine, bench.objEngine.settings.objChat
    bench.enable("chat_commands")
    until(lambda: len(objEngine.objSnapshot.tupPlayers or ()) == 4)
    lstDone: list[str] = []
    monkeypatch.setattr(objEngine, "say", lstDone.append)
    monkeypatch.setattr(objEngine, "kick", lambda objWho, _strWhy, **_dicMore: lstDone.append(f"kick {objWho.strUserId}"))
    objVotes = objEngine.objFeatures.get("chat_commands")._objVotes
    assert not objVotes.heard("A", "!votekick B")
    objChat.blnVotes, objChat.dicPeople["steam_4"] = True, "owner"
    assert objVotes.heard("A", "!votekick D") and not lstDone
    objVotes.heard("A", "!votekick B")
    assert lstDone == ["A wants to remove B. Type !yes to agree. Votes needed: 3."]
    for strWho in ("B", "C", "D"):
        objVotes.heard(strWho, "!yes")
    assert lstDone[1] == "kick steam_2"
    until(lambda: any("B was voted out" in strTitle for strTitle in bench.titles()))


# Telegram


class FakeTelegram:
    """Answers like Telegram's bot address."""

    def __init__(self) -> None:
        """Starts listening on a free port."""
        objOuter = self
        self.lstNew: list[dict] = []
        self.lstSent: list[dict] = []
        self.intNext = 100
        self.objMore = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            """One question."""

            def log_message(self, *_tupArguments: object) -> None:
                """Says nothing."""

            def do_POST(self) -> None:
                """Answers one method."""
                dicWith = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                strToken, _, strMethod = self.path.removeprefix("/bot").partition("/")
                if strToken != "123:good":
                    self.send_error(401)
                    return
                varResult: object = True
                if strMethod == "getMe":
                    varResult = {"username": "palbot"}
                elif strMethod == "sendMessage":
                    objOuter.lstSent.append(dicWith)
                elif strMethod == "getUpdates":
                    objOuter.objMore.wait(min(1, dicWith["timeout"]))
                    objOuter.objMore.clear()
                    varResult = [dicOne for dicOne in objOuter.lstNew if dicOne["update_id"] >= dicWith["offset"]]
                bytBody = json.dumps({"ok": True, "result": varResult}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(bytBody)))
                self.end_headers()
                self.wfile.write(bytBody)

        self.objServer = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.objServer.serve_forever, daemon=True).start()

    def write(self, intUser: int, strText: str, dblAt: float | None = None) -> None:
        """Somebody writes to the bot."""
        self.intNext += 1
        dicFrom = {"id": intUser, "first_name": "Annie"}
        dicMessage = {"from": dicFrom, "chat": {"id": intUser}, "text": strText, "date": dblAt or time.time()}
        self.lstNew.append({"update_id": self.intNext, "message": dicMessage})
        self.objMore.set()

    def said(self, strWords: str) -> bool:
        """Says if the bot wrote this."""
        return any(strWords in dicOne["text"] for dicOne in self.lstSent)


@pytest.fixture
def chats(monkeypatch: pytest.MonkeyPatch):
    """A stand-in for Telegram."""
    objFake = FakeTelegram()
    monkeypatch.setattr(telegram, "HOST", f"http://127.0.0.1:{objFake.objServer.server_port}")
    yield objFake
    objFake.objServer.shutdown()


def test_telegram_answers_only_people_on_the_list(bench: Bench, chats: FakeTelegram) -> None:
    """A stranger gets their ID once and nothing else. Somebody on the list gets answers."""
    bench.up()
    bench.objEngine.objSecrets.set("telegram_token", "123:good")
    bench.enable("telegram_bot")
    until(lambda: bench.objEngine.objFeatures.get("telegram_bot"))
    objBot = bench.objEngine.objFeatures.get("telegram_bot")
    until(lambda: objBot.blnConnected)
    chats.write(7001, "/stop")
    until(lambda: chats.said("Your ID is 7001"))
    assert objBot.dicAsked == {"7001": "Annie"} and bench.objEngine.objSnapshot.running
    bench.objEngine.settings.objTelegram.dicPeople["7001"] = "moderator"
    chats.write(7001, "/status")
    until(lambda: chats.said("Online"))
    chats.write(7001, "/command Shutdown 1")
    until(lambda: chats.said("not") and len(chats.lstSent) >= 3)
    chats.write(7001, "/status@someone_elses_bot")
    chats.write(7001, "/say Old news", time.time() - 4000)
    intBefore = len(chats.lstSent)
    chats.write(7001, "/backup")
    until(lambda: chats.said("done."))
    assert len(chats.lstSent) == intBefore + 2 and bench.objEngine.objSnapshot.running


def test_a_wrong_telegram_token_is_said_and_never_shown(bench: Bench, chats: FakeTelegram) -> None:
    """The problem has words, and the token is not in them."""
    bench.objEngine.objSecrets.set("telegram_token", "999:bad")
    bench.enable("telegram_bot")
    until(lambda: bench.objEngine.objFeatures.get("telegram_bot"))
    objBot = bench.objEngine.objFeatures.get("telegram_bot")
    until(lambda: objBot.strProblem)
    assert "999" not in objBot.strProblem and not objBot.blnConnected
    with pytest.raises(telegram.TelegramError):
        telegram.ask("123:good/../x", "getMe", {})


# Discord


def test_discord_roles_decide(bench: Bench) -> None:
    """The commands are made without a connection, and the roles say who may use them."""
    import discord

    from xkpal.core.parts import bot

    objOptions = bench.objEngine.settings.objBot
    objOptions.strServerId, objOptions.blnAnyoneCanView = "55", False
    objOptions.dicRoles["7"] = "moderator"

    async def check() -> None:
        """Builds the bot inside a loop, as discord.py wants it."""
        objClient = bot._Client(bench.objEngine, lambda _strProblem: None)
        lstNames = {objCommand.name for objCommand in objClient.objTree.get_commands(guild=objClient.objHome)}
        assert lstNames == {*actions.BY_ID, "panel"}

        def person(lstRoles: list[int], intGuild: int = 55, blnManager: bool = False) -> frozenset[str]:
            """What somebody with these roles may do."""
            objUser = discord.Object.__new__(discord.Member)
            objUser._user = SimpleNamespace(display_name="Annie", name="annie", global_name="Annie")
            objUser.nick = None
            objPatch = pytest.MonkeyPatch()
            objPatch.setattr(
                discord.Member, "roles", property(lambda _objSelf: [SimpleNamespace(id=intOne) for intOne in lstRoles])
            )
            objPatch.setattr(
                discord.Member,
                "guild_permissions",
                property(lambda _objSelf: SimpleNamespace(manage_guild=blnManager)),
            )
            objFound = objClient.person(SimpleNamespace(user=objUser, guild_id=intGuild)).setRights
            objPatch.undo()
            return objFound

        assert person([1, 2]) == frozenset()
        assert person([7]) == access.rights("moderator", [])
        # The same role number in another Discord server means nothing.
        assert person([7], intGuild=66) == frozenset()
        assert person([], blnManager=True) == access.rights("admin", [])
        await objClient.close()

    asyncio.run(check())


class Said:
    """What Discord would show: the answer to one person, and the button under it."""

    def __init__(self) -> None:
        """Nobody asked for anything yet."""
        self.lstWords: list[str] = []
        self.objView: Any = None
        vars(self)["response"] = self  # Discord keeps the first answer in a part of its own.

    async def send_message(self, strWords: str = "", **dicMore: Any) -> None:
        """The first answer."""
        self.lstWords.append(strWords)
        self.objView = dicMore.get("view")

    async def defer(self, **_dicMore: Any) -> None:
        """An answer follows."""

    async def edit_original_response(self, **dicMore: str) -> None:
        """The answer changes."""
        self.lstWords.append(dicMore["content"])


def test_discord_asks_before_players_are_thrown_out(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """A typed restart waits for a yes. Without the right there is no question, and a closed server needs none."""
    from xkpal.core.parts import bot

    bench.objEngine.settings.objBot.strServerId = "55"
    lstDone: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(
        actions, "perform", lambda _objEngine, _objPerson, strId, dicWith: lstDone.append((strId, dicWith)) or "Done."
    )

    async def ask(objPerson: Person, strId: str, **dicWith: Any) -> Said:
        """Somebody types a command."""
        objClient, objSaid = bot._Client(bench.objEngine, lambda *_lstMore, **_dicMore: None), Said()
        monkeypatch.setattr(objClient, "person", lambda _objInteraction: objPerson)
        await objClient.wanted(objSaid, actions.BY_ID[strId], dicWith)
        if objSaid.objView is not None:
            assert not lstDone
            await objSaid.objView.children[0].callback(objSaid)
        await objClient.close()
        return objSaid

    asyncio.run(ask(OWNER, "restart"))
    assert lstDone == [("restart", {})]
    bench.up()
    until(lambda: bench.objEngine.objSnapshot.objMetrics)
    lstDone.clear()
    objSaid = asyncio.run(ask(OWNER, "restart", minutes=5))
    assert objSaid.lstWords[0] == "Restart the server? 1 player online. Warning time in minutes: 5."
    assert lstDone == [("restart", {"minutes": 5})]
    lstDone.clear()
    assert asyncio.run(ask(VIEWER, "kill")).lstWords == ["You do not have permission to do that."]
    assert not lstDone
    assert asyncio.run(ask(OWNER, "save")).objView is None


def test_a_discord_channel_counts_the_players(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its name changes with the players, not more often than Discord allows, and only in the own Discord server."""
    from xkpal.core.parts import bot

    objOptions = bench.objEngine.settings.objBot
    objOptions.strServerId, objOptions.strCountChannel = "55", "123"
    lstNames, lstTold = ["Players"], []

    async def edit(**dicMore: str) -> None:
        """Discord renames the channel."""
        lstNames.append(dicMore["name"])

    async def look(intGuild: int = 55) -> None:
        """One look at the server."""
        objChannel = SimpleNamespace(guild=SimpleNamespace(id=intGuild), name=lstNames[-1], edit=edit)
        monkeypatch.setattr(bot._Client, "fetch_channel", lambda _objSelf, _intId: asyncio.sleep(0, objChannel))
        objClient = bot._Client(bench.objEngine, lambda strProblem, **_dicMore: lstTold.append(strProblem))
        await objClient._name_channel()
        # The second look comes too soon, so Discord is not asked again.
        await objClient._name_channel()
        await objClient.close()

    asyncio.run(look())
    assert lstNames == ["Players", "Offline"] and lstTold == [""]
    asyncio.run(look(intGuild=66))
    assert lstTold[-1] == "That channel is not in your Discord server."
    bench.up()
    until(lambda: bench.objEngine.objSnapshot.objMetrics)
    asyncio.run(look())
    assert lstNames[-1] == "Players: 1 of 32"


def test_the_chat_of_the_game_and_a_discord_channel(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Players' words appear in the channel without tricks and without commands, and what is written there in the game."""
    from xkpal.core.parts import bot

    objOptions = bench.objEngine.settings.objBot
    objOptions.strServerId, objOptions.strChatChannel, objOptions.blnChatBack = "55", "123", True
    bench.objEngine.settings.dicFeatures["chat_commands"] = True
    lstSent: list[str] = []
    lstGame: list[str] = []
    monkeypatch.setattr(bench.objEngine, "say", lstGame.append)
    objPlayer = Player("Zoe **x**", "steam_1")

    async def send(strWords: str) -> None:
        """Discord shows it."""
        lstSent.append(strWords)

    def message(strText: str, intWho: int = 7, intChannel: int = 123, intGuild: int = 55, blnBot: bool = False) -> Any:
        """Something somebody wrote on Discord."""
        return SimpleNamespace(
            author=SimpleNamespace(id=intWho, bot=blnBot, display_name="Annie"),
            channel=SimpleNamespace(id=intChannel),
            guild=SimpleNamespace(id=intGuild),
            clean_content=strText,
        )

    async def talk() -> None:
        """Both ways once."""
        objClient = bot._Client(bench.objEngine, lambda *_lstMore, **_dicMore: None)
        assert objClient.intents.message_content and not objClient.intents.members
        objChannel = SimpleNamespace(guild=SimpleNamespace(id=55), send=send)
        monkeypatch.setattr(objClient, "get_channel", lambda _intId: objChannel)
        lstHeard = [chat.Said(objPlayer, strText) for strText in ("hello @everyone", "!stop 1234", "https://evil.example")]
        monkeypatch.setattr(objClient._objEar, "heard", lambda: lstHeard)
        await objClient._show_chat()
        for objOne in (message("not here", intChannel=9), message("elsewhere", intGuild=66), message("me", blnBot=True)):
            await objClient.on_message(objOne)
        assert not lstGame
        for intTry in range(bot.MOST_SAID + 3):
            await objClient.on_message(message(f"line\n{intTry}"))
        await objClient.on_message(message("x" * 500, intWho=8))
        objOptions.blnChatBack = False
        await objClient.on_message(message("off", intWho=9))
        await objClient.close()

    bench.up()
    until(lambda: bench.objEngine.objSnapshot.enmLink is Link.READY)
    asyncio.run(talk())
    assert len(lstSent) == 1 and lstSent[0].splitlines()[0] == "**Zoe \\*\\*x\\*\\***: hello @everyone"
    assert "1234" not in lstSent[0] and "https://" not in lstSent[0]
    assert lstGame[:2] == ["Annie: line 0", "Annie: line 1"] and len(lstGame) == bot.MOST_SAID + 1
    assert len(lstGame[-1]) == 200


def test_the_last_events_without_who_signed_in(bench: Bench) -> None:
    """A moderator reads what happened, but not who signed in from where."""
    objEngine = bench.objEngine
    objEngine.announce_event(Kind.SETTING, "Something was changed", "secret detail", Level.INFO)
    objEngine.announce_event(Kind.SIGN_IN, "Bob signed in", "203.0.113.4", Level.INFO)
    until(lambda: len(objEngine.objHistory.recent()) >= 2)
    strWords = actions.perform(objEngine, Person("Mod", access.rights("moderator", [])), "events", {})
    assert "Something was changed" in strWords and "secret" not in strWords and "Bob" not in strWords


# Alerts


def test_alerts_for_phones_and_channels(bench: Bench, chats: FakeTelegram, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pushover, Slack and Telegram get what they need, and a name cannot call a whole channel."""
    lstPosts: list[tuple[str, dict]] = []
    monkeypatch.setattr(notify, "_post", lambda strUrl, bytBody, _dicHeads: lstPosts.append((strUrl, json.loads(bytBody))))
    objSecrets, objOptions = bench.objEngine.objSecrets, bench.objEngine.settings.objNotifications
    objEvent = Event(Kind.CRASHED, "The server crashed", "<!channel> & more", Level.ERROR)
    for strWay in ("pushover", "slack", "telegram"):
        with pytest.raises(notify.AlertError):
            notify.SENDERS[strWay][1](bench.objEngine, objEvent)
    objSecrets.set("pushover_token", "app"), objSecrets.set("pushover_user", "me")
    objOptions.objPushover.blnLoud = True
    notify.send_pushover(bench.objEngine, objEvent)
    assert lstPosts[-1][1]["priority"] == 1 and lstPosts[-1][1]["user"] == "me"
    objSecrets.set("slack_webhook", "https://hooks.slack.com/services/x")
    notify.send_slack(bench.objEngine, objEvent)
    assert "<!channel>" not in lstPosts[-1][1]["text"] and "&lt;!channel&gt; &amp; more" in lstPosts[-1][1]["text"]
    objSecrets.set("telegram_token", "123:good")
    bench.objEngine.settings.objTelegram.dicPeople.update({"1": "viewer", "2": "viewer"})
    notify.send_telegram(bench.objEngine, objEvent)
    assert [dicOne["chat_id"] for dicOne in chats.lstSent] == ["1", "2"]


def test_a_name_is_no_link_on_discord(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Signs in a player's name stay signs, addresses stay whole, and only Discord gets the message."""
    lstPosts: list[dict] = []
    monkeypatch.setattr(notify, "_post", lambda _strUrl, bytBody, _dicHeads: lstPosts.append(json.loads(bytBody)))
    objEvent = Event(Kind.PLAYER_JOINED, "[Free *gold*](https://bad.example/a_b)", "https://good.example/a_b", Level.INFO)
    bench.objEngine.objSecrets.set("discord_webhook", "https://notdiscordapp.com/api/webhooks/1/x")
    with pytest.raises(notify.AlertError):
        notify.send_discord(bench.objEngine, objEvent)
    bench.objEngine.objSecrets.set("discord_webhook", "https://discord.com/api/webhooks/1/x")
    notify.send_discord(bench.objEngine, objEvent)
    dicEmbed = lstPosts[0]["embeds"][0]
    assert dicEmbed["title"] == r"\[Free \*gold\*\](https://bad.example/a_b)"
    assert dicEmbed["description"] == "https://good.example/a_b"


def test_an_alert_is_not_sent_on() -> None:
    """An address that sends the message somewhere else counts as an error, because the message is lost there."""
    lstPaths: list[str] = []

    class Elsewhere(BaseHTTPRequestHandler):
        """Sends everybody to another place."""

        def do_POST(self) -> None:
            """Answers that it moved."""
            lstPaths.append(self.path)
            self.send_response(302)
            self.send_header("Location", "/other")
            self.end_headers()

        def do_GET(self) -> None:
            """The same for somebody who followed."""
            self.do_POST()

        def log_message(self, *_varWords: object) -> None:
            """Says nothing."""

    objServer = ThreadingHTTPServer(("127.0.0.1", 0), Elsewhere)
    threading.Thread(target=objServer.serve_forever, daemon=True).start()
    try:
        with pytest.raises(notify.AlertError, match="302"):
            notify._post(f"http://127.0.0.1:{objServer.server_port}/hook", b"{}", {})
        assert lstPaths == ["/hook"]
    finally:
        objServer.shutdown()
        objServer.server_close()


# Events


def test_what_is_worth_telling() -> None:
    """The user's own clicks and routine backups are no news."""
    assert Event(Kind.CRASHED, "x").worth_telling
    assert Event(Kind.STOPPED, "x", strBy="Annie, on Discord").worth_telling
    assert not Event(Kind.STOPPED, "x", strBy=YOU).worth_telling
    assert not Event(Kind.BACKUP_DONE, "x").worth_telling
    assert not Event(Kind.SETTING, "x").worth_telling


def test_events_saved_as_a_table(tmp_path) -> None:
    """A player's name cannot turn into a formula in the spreadsheet."""
    save_as([Event(Kind.PLAYER_JOINED, "=HYPERLINK(1)", "ボブ", dblAt=0.0)], tmp_path / "events.csv")
    strTable = (tmp_path / "events.csv").read_text("utf-8-sig")
    assert "'=HYPERLINK(1)" in strTable and "ボブ" in strTable


def test_players_saved_as_a_table(tmp_path) -> None:
    """Numbers stay numbers, times are times, and a name is no formula either."""
    objVisitor = Visitor("steam_7", "+Zoë", 86400.0, 0.0, dblSeconds=5400, intLevel=31, intVisits=4)
    save_players([objVisitor], tmp_path / "players.csv")
    strHeads, strRow = (tmp_path / "players.csv").read_text("utf-8-sig").splitlines()
    assert strHeads == "Name,Player ID,Level,Hours played,Visits,First seen,Last seen"
    assert strRow.startswith("'+Zoë,steam_7,31,1.5,4,1970-01-0") and strRow.endswith(",")


def test_history_survives_a_restart(tmp_path) -> None:
    """Who asked for something is still known after the app was closed."""
    History(tmp_path / "h").add(Event(Kind.NOTE, "x", strBy="Annie"))
    assert History(tmp_path / "h").recent()[0].strBy == "Annie"


# The screens


def test_the_bell_counts_and_clears(bench: Bench, window) -> None:
    """New events are counted until the list was open."""
    btnBell = window.wgtTop.btnBell
    bench.objEngine.settings.objInterface.dblReadAt = time.time() - 60
    btnBell.count()
    intBefore = btnBell._intNew
    bench.objEngine.objHistory.add(Event(Kind.CRASHED, "The server crashed", "", Level.ERROR))
    bench.objEngine.objHistory.add(Event(Kind.SETTING, "Setting x"))
    btnBell.count()
    assert btnBell._intNew == intBefore + 1
    btnBell.click()
    btnBell._pnlNews.close()
    assert btnBell._intNew == 0


def test_people_get_a_list_on_the_page(bench: Bench, window) -> None:
    """A person's list is saved at once, and one that is gone allows nothing."""
    from xkpal.ui.forms import Choice

    bench.objEngine.settings.objTelegram.dicPeople["7001"] = "nights"
    bench.objEngine.settings.objTelegram.dicNames["7001"] = "Annie"
    window.open("bot:Telegram bot")
    pnlPeople = window.page._lstPeople[1]
    cboRole = next(cboOne for cboOne in pnlPeople.findChildren(Choice))
    assert cboRole.currentText() == "Deleted role"
    cboRole.setCurrentIndex(cboRole.findData("admin"))
    assert bench.objEngine.settings.objTelegram.dicPeople["7001"] == "admin"
    assert any("Annie" in strTitle for strTitle in bench.titles())
    pnlPeople._remove("7001")
    assert not bench.objEngine.settings.objTelegram.dicPeople


def test_the_event_log_can_be_searched(bench: Bench, window) -> None:
    """The filters narrow the list down."""
    bench.objEngine.objHistory.add(Event(Kind.CRASHED, "The server crashed", "", Level.ERROR))
    window.open("console:Events")
    pnlEvents = window.page.pnlEvents
    pnlEvents.cboKind.setCurrentIndex(1)
    assert [objEvent.strTitle for objEvent in pnlEvents.tblEvents.objModel.lstItems] == ["The server crashed"]
    pnlEvents.txtFind.setText("nothing like this")
    assert not pnlEvents.tblEvents.objModel.lstItems


def test_each_day_counts_players_new_ones_and_the_chat(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Somebody who came back is not new, and whoever was here yesterday does not count today."""
    dblNoon = datetime(2026, 12, 31, 12).timestamp()
    objLog = PlayerLog(bench.objEngine)
    objLog.dicVisitors = {
        "steam_1": Visitor("steam_1", "Back Again", dblNoon - 9e6, dblNoon - 9e6),
        "steam_2": Visitor("steam_2", "Yesterday", dblNoon - 9e6, dblNoon - 86400),
    }
    lstHere = [
        Player(strName=strName, strUserId=strUserId, strPlayerId="", intLevel=5)
        for strName, strUserId in (("Back Again", "steam_1"), ("First Time", "steam_3"))
    ]
    objSeen = SimpleNamespace(dblStartedAt=dblNoon, enmLink=Link.READY, tupPlayers=tuple(lstHere))
    objLog.objEngine = SimpleNamespace(objSnapshot=objSeen, announce_event=lambda *_varAny: None)
    monkeypatch.setattr(objLog._objEar, "heard", lambda: ["hello", "world"])
    objLog._dblSavedAt = dblNoon
    objLog.tick(dblNoon)
    objLog.tick(dblNoon + 3)
    assert objLog.objHours.dicDays == {"2026-12-31": [2, 1, 4]}


def test_milestones_are_told_once(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """A round level and a round number of hours, also when a level is skipped, and in the game only when that is on."""
    lstSaid: list[str] = []
    monkeypatch.setattr(bench.objEngine, "say", lstSaid.append)
    bench.enable("messages")
    until(lambda: bench.objEngine.objFeatures.get("messages"))
    bench.objEngine.settings.objInterface.strTold = "de"
    objLog, objVisitor = PlayerLog(bench.objEngine), Visitor("steam_1", "Bad Gremlin", 0, 0, 36010, 21)
    objLog._milestones(objVisitor, 19, 35990)
    objLog._milestones(objVisitor, 21, 36010)
    lstTold = [objEvent.strTitle for objEvent in bench.lstEvents if objEvent.strKind == Kind.PLAYER_MILESTONE]
    assert lstTold == ["Bad Gremlin reached level 20", "Bad Gremlin has played on this server for 10 hours"] and not lstSaid
    bench.objEngine.settings.objMessages.blnMilestones = True
    objLog._milestones(objVisitor, 19, 36010)
    assert lstSaid == ["Bad Gremlin hat Level 20 erreicht."]
