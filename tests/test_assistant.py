"""The assistant and the commands in the chat of the games: who is heard, who is believed, and what is never told."""

from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest

from conftest import until
from test_games_server import add_standin, games  # noqa: F401 - the fixture is used by its name
from xkpal.core import remote, thinking
from xkpal.core.games import catalog, profiles
from xkpal.core.games.asking import Player
from xkpal.core.parts import assistant

ADMIN, EVE = "76561198000000001", "76561198000000002"


@pytest.fixture
def heard(bench, games, tmp_path, monkeypatch):  # noqa: F811
    """A server whose words are collected, with the commands and the assistant on."""
    objServer = add_standin(games, tmp_path / "mine")
    objServer.objOwn.strName = "Blood Gulch nights"
    lstSaid: list[str] = []
    monkeypatch.setattr(type(objServer), "say", lambda _objSelf, strText: lstSaid.append(strText))
    for strPart in ("chat_commands", "assistant"):
        bench.enable(strPart)
        until(lambda strPart=strPart: bench.objEngine.objFeatures.get(strPart))
    monkeypatch.setattr(assistant, "PAUSE", 0)
    monkeypatch.setattr(assistant, "_BETWEEN", 0)
    monkeypatch.setattr("xkpal.core.parts.chat.PAUSE", 0)
    return SimpleNamespace(bench=bench, server=objServer, said=lstSaid, part=bench.objEngine.objFeatures.get("assistant"))


# Whose words they are


@pytest.mark.parametrize(
    ("strUserId", "strBefore", "strIs"),
    [
        (f"Steam_{ADMIN}", f"Chat (from 'Steam_{ADMIN}', entity id '1', to 'Global'): 'Ann': ", f"steam_{ADMIN}"),
        ("[U:1:39734273]", '"Ann<2><[U:1:39734273]><CT>" say "', f"steam_{ADMIN}"),
        # Somebody who carries the account of the admin in the name, or writes a whole line of the log.
        ("[U:1:39734273]", '"Eve<2><[U:1:39734273]><CT>" say "<3><[U:1:39734274]><CT>" say "', ""),
        (ADMIN, f"[SteamID:{EVE}] {ADMIN} : ", ""),
        # The game writes no account, so nothing is proven.
        ("", f"[10:00:00] [Server thread/INFO]: * Eve {ADMIN} ]: <Ann> ", ""),
        ("12345", "12345", ""),
    ],
)
def test_only_the_game_itself_proves_who_wrote(strUserId: str, strBefore: str, strIs: str) -> None:
    """A name can be anybody's."""
    assert profiles.proven(strUserId, strBefore) == strIs


def test_the_family_of_half_life_tells_its_chat() -> None:
    """Counter-Strike, Team Fortress, Garry's Mod and the others, and nobody is left out because of a gap in a pattern."""
    for objGame in catalog.all_games():
        assert not any("{{" in (objGame.says(strWhat) or "") for strWhat in ("ready", "in", "out", "chat")), objGame.strId
    for strId in ("counter-strike2", "team-fortress2", "garrys-mod", "left-4-dead2", "counter-strike16"):
        objGame = catalog.of(strId)
        assert "say" in objGame.text("say") and objGame.says("chat")


# Commands


def test_everybody_may_ask_and_only_the_proven_may_do(heard, monkeypatch) -> None:
    """Somebody who only has the name of the admin gets no more than everybody else."""
    objChat, lstDone = heard.bench.objEngine.objFeatures.get("chat_commands"), []
    heard.bench.objEngine.settings.objChat.dicPeople[f"steam_{ADMIN}"] = "owner"
    monkeypatch.setattr("xkpal.core.actions.do_with", lambda _objServer, strDo: lstDone.append(strDo) or "Started.")
    monkeypatch.setattr(type(heard.server), "act", lambda _objSelf, strWhat, strWho: lstDone.append((strWhat, strWho)))
    heard.server.objLadder.look([Player("Ann", 3), Player("Bob", 1)], "one", 1000.0)
    heard.server.objLadder.of("Ann").intRank = 12
    heard.server.objLadder.of("Ann").intRated = 1

    def type_in(strText: str, strAccount: str = "") -> str:
        """Writes it, and waits for the answer."""
        heard.said.clear()
        objChat.heard_in(heard.server, "Ann", strText, strAccount)
        until(lambda: heard.said, 3)
        return heard.said[0]

    assert type_in("!top") == "Ann (12)"
    assert type_in("!players") == "Nobody is playing right now." and type_in("!next") == "No restart is planned."
    assert "!top" in type_in("!help") and "!restart" not in type_in("!help")
    assert "!restart" in type_in("!help", f"steam_{ADMIN}")
    assert type_in("!restart", f"steam_{ADMIN}") == "Started." and lstDone == ["restart"]
    assert type_in("!kick Bob the builder", f"steam_{ADMIN}") == "Done." and lstDone[-1] == ("kick", "Bob the builder")
    assert type_in("!kick", f"steam_{ADMIN}") == "Add the name of a player."
    heard.said.clear()
    for strText, strAccount in (("!restart", ""), ("!restart", f"steam_{EVE}"), ("!nothing", ""), ("top", "")):
        objChat.heard_in(heard.server, "Ann", strText, strAccount)
    time.sleep(0.3)
    assert not heard.said and len(lstDone) == 2


def test_a_line_of_the_log_reaches_both(heard, monkeypatch) -> None:
    """From the pattern of the game to the answer."""
    monkeypatch.setattr(thinking, "think", lambda *_tupAll, **_dicMore: "At five.")
    heard.server._understand("[10:00:00] [Server thread/INFO]: <Ann> !status")
    until(lambda: heard.said == ["0 of 20 players"], 3)
    heard.server._understand("[10:00:01] [Server thread/INFO]: <Ann> joyeuse, when is the restart?")
    until(lambda: heard.said[-1] == "Joyeuse: At five.", 3)
    heard.server.objOwn.strAssistant = ""
    heard.server._understand("[10:00:02] [Server thread/INFO]: <Ann> !ask again")
    time.sleep(0.3)
    assert len(heard.said) == 2


# The assistant


def test_what_counts_as_a_question(heard) -> None:
    """Its name or the command at the beginning, and never its own answer."""
    for strText, strIs in (
        ("Joyeuse, how do I get iron?", "how do I get iron?"),
        ("hey joyeuse how do I get iron?", "how do I get iron?"),
        ("!ask how do I get iron?", "how do I get iron?"),
        ("@Joyeuse", "Hello!"),
        ("Joyeuse: I am a program.", None),
        ("joyeuses fêtes", None),
        ("I like Joyeuse", None),
        ("!asking", None),
    ):
        assert heard.part.question(strText) == strIs, strText
    assert heard.part.question("Joyeuse, hi", "command") is None and heard.part.question("!ask hi", "command") == "hi"
    heard.bench.objEngine.settings.objAssistant.strName = "Cortex (bot)"
    assert heard.part.question("cortex (bot) hi") == "hi"


def test_it_is_told_no_names_and_remembers_for_a_while(heard, monkeypatch) -> None:
    """It knows the server and the rank of whoever asks. Another player does not hear of it."""
    lstAsked: list[tuple] = []
    monkeypatch.setattr(
        thinking, "think", lambda _objEngine, *tupAll, **_dicMore: lstAsked.append(tupAll) or "**Joyeuse:** `Dig`\ndown."
    )
    heard.bench.objEngine.settings.objAssistant.strNotes = "The Discord is in the spawn."
    heard.server.objOwn.strRestartAt = "05:00"
    heard.server.objLadder.look([Player("Ann", 3)], "one", 1000.0)
    for strName, strText in (("Ann", "!ask iron"), ("Ann", "!ask and gold"), ("Bob", "!ask iron")):
        intBefore = len(heard.said)
        heard.part.heard_in(heard.server, strName, strText, "")
        until(lambda intBefore=intBefore: len(heard.said) > intBefore, 3)
    assert heard.said == ["Joyeuse: Dig down."] * 3
    strOrder, lstFacts, lstBefore, strAsked = lstAsked[1]
    assert "You are Joyeuse" in strOrder and strAsked == "and gold" and lstBefore == [("iron", "Dig down.")]
    strFacts = "\n".join(lstFacts)
    assert all(
        strOne in strFacts for strOne in ("Blood Gulch nights", "05:00", "no rank yet", "The Discord is in the spawn.")
    )
    assert not any(strOne in strFacts for strOne in ("Ann", "Bob", str(heard.server.port)))
    assert lstAsked[2][2] == []


def test_nobody_asks_too_much(heard, monkeypatch) -> None:
    """Each player waits, and an hour has an end. Nobody hears anything about it, because that would be spam too."""
    monkeypatch.setattr(thinking, "think", lambda *_tupAll, **_dicMore: "Yes.")
    heard.bench.objEngine.settings.objAssistant.intEachHour = 2
    for strName in ("Ann", "Bob", "Cat", "Dan"):
        heard.part.heard_in(heard.server, strName, "!ask hi", "")
        time.sleep(0.1)
    assert len(heard.said) == 2
    heard.part._lstAnswers.clear()
    monkeypatch.setattr(assistant, "PAUSE", 60)
    for _intAt in range(3):
        heard.part.heard_in(heard.server, "Eve", "!ask hi", "")
    time.sleep(0.3)
    assert len(heard.said) == 3


def test_natural_talk(heard, monkeypatch) -> None:
    """It follows the chat, joins in when it fits, and calls people by name. Whoever thinks for it never reads a name."""
    lstAsked: list[tuple[str, bool]] = []
    dicSays = {"diamonds": "Nice find, Player 1!", "come here": "-", "why?": "You: Because."}

    def think(*tupAll: Any, blnTalk: bool = False) -> str:
        """Says what fits the newest line."""
        lstAsked.append((tupAll[-1], blnTalk))
        return next((strIs for strHas, strIs in dicSays.items() if strHas in tupAll[-1].splitlines()[-1]), "-")

    monkeypatch.setattr(thinking, "think", think)
    for strName, dblIs in (("_LISTENS", 0), ("_BREATH", 0), ("_LOOKS", 0.01)):
        monkeypatch.setattr(assistant, strName, dblIs)

    def write(strName: str, strText: str) -> None:
        """A line of the log, and a moment for it."""
        heard.server._understand(f"[10:00:00] [Server thread/INFO]: <{strName}> {strText}")
        time.sleep(0.3)

    write("Ann", "I found diamonds")
    assert not lstAsked, "usually somebody has to call it"
    heard.server.objOwn.strAssistant = "always"
    write("Ann", "I found diamonds")
    assert heard.said == ["Joyeuse: Nice find, Ann!"]
    write("Bob", "ann, come here")
    assert lstAsked[-1] == ("Player 1: I found diamonds\nYou: Nice find, Player 1!\nPlayer 2: Player 1, come here", True)
    for strText in ("!top", "/help", "Joyeuse: Nice find, Ann!"):
        write("Bob", strText)
    assert len(lstAsked) == 2 and [strOne for strOne in heard.said if "Joyeuse" in strOne] == ["Joyeuse: Nice find, Ann!"]
    write("Bob", "Joyeuse, why?")
    assert heard.said[-1] == "Joyeuse: Because." and lstAsked[-1][0].endswith("Player 2: Joyeuse, why?")
    write("Bob", "I want to die")
    assert "That sounds serious" in " ".join(heard.said)
    assert len(lstAsked) == 3
    # The same words are old by now, so they do not count again.
    write("Ann", "anybody here?")
    assert len(lstAsked) == 4
    heard.server.objOwn.strAssistant = "command"
    write("Ann", "Joyeuse, hello")
    assert len(lstAsked) == 4


def test_natural_talk_takes_its_time(heard, monkeypatch) -> None:
    """Several lines in a row are one thought. Whoever calls it is not kept waiting, and half of the hour is for them."""
    lstAsked: list[str] = []
    monkeypatch.setattr(thinking, "think", lambda *tupAll, **_dicMore: lstAsked.append(tupAll[-1]) or "-")
    for strName, dblIs in (("_LISTENS", 0.6), ("_BREATH", 60), ("_LOOKS", 0.02)):
        monkeypatch.setattr(assistant, strName, dblIs)
    heard.server.objOwn.strAssistant = "always"

    def write(strText: str) -> None:
        """A line of Ann."""
        heard.part.heard_in(heard.server, "Ann", strText, "")

    for strText in ("so", "I was mining", "and fell into lava"):
        write(strText)
    until(lambda: lstAsked, 5)
    assert len(lstAsked) == 1 and lstAsked[0].count("\n") == 2
    write("again")
    time.sleep(1)
    assert len(lstAsked) == 1, "it does not think all the time"
    write("Joyeuse, help")
    until(lambda: len(lstAsked) == 2, 5)
    monkeypatch.setattr(assistant, "_BREATH", 0)
    heard.bench.objEngine.settings.objAssistant.intEachHour = 4
    write("well")
    time.sleep(1.2)
    assert len(lstAsked) == 2
    write("!ask help")
    until(lambda: len(lstAsked) == 3, 5)
    # Nobody is looked after for nothing.
    until(lambda: not heard.part._dicTalks[heard.server.objOwn.strId].blnMinded, 5)


def test_what_the_app_says_is_no_question(heard, monkeypatch) -> None:
    """Some games write the words of the server into the log like those of a player."""
    monkeypatch.undo()
    monkeypatch.setattr(type(heard.server), "_tell", lambda _objSelf, _strLine: "")
    lstHeard: list[str] = []
    monkeypatch.setattr(
        type(heard.part), "heard_in", lambda _objSelf, _objServer, _strName, strText, _strId: lstHeard.append(strText)
    )
    heard.server.say("The server restarts; soon")
    heard.server._understand("[10:00:00] [Server thread/INFO]: <Server> The server restarts; soon")
    heard.server._understand("[10:00:00] [Server thread/INFO]: <Ann> The server restarts again")
    assert lstHeard == ["The server restarts again"]


def test_long_answers_bad_words_and_hard_moments(heard, monkeypatch) -> None:
    """Three lines at most, nothing from the list of words, and our own words when somebody is not well."""
    lstAsked: list[str] = []
    monkeypatch.setattr(thinking, "think", lambda *tupAll, **_dicMore: lstAsked.append(tupAll[-1]) or "word " * 300)
    heard.part.heard_in(heard.server, "Ann", "!ask tell me everything", "")
    until(lambda: len(heard.said) == 3, 3)
    assert all(len(strOne) <= 180 for strOne in heard.said) and heard.said[-1].endswith("...")
    heard.bench.objEngine.settings.dicFeatures["player_rules"] = True
    heard.bench.objEngine.settings.objRules.lstWords = ["word"]
    assert heard.part.answer("x", []) == "I would rather not say that."
    assert heard.part.answer("I want to die", []) == assistant.CARE_SAYS and "I want to die" not in lstAsked


def test_when_nobody_thinks(heard) -> None:
    """Without an account there is no answer. The host reads why, and the players that it is not now."""
    heard.part.heard_in(heard.server, "Ann", "!ask hi", "")
    until(lambda: heard.said, 3)
    assert heard.said == ["Joyeuse: I cannot think right now. Ask me again later."]
    assert heard.part.strProblem == "Sign in with your xKiller account first."


def test_in_palworld(bench, monkeypatch) -> None:
    """Its chat is read from the log of the server. It knows the settings that are not the usual ones, and no password."""
    lstAsked: list[tuple] = []
    lstSaid: list[str] = []
    monkeypatch.setattr(
        thinking, "think", lambda _objEngine, *tupAll, **_dicMore: lstAsked.append(tupAll) or "Twice as fast."
    )
    monkeypatch.setattr(bench.objEngine, "say", lstSaid.append)
    bench.objEngine.objWorld.write({"ExpRate": "2.000000"})
    bench.up()
    bench.enable("assistant")
    until(lambda: bench.objEngine.objFeatures.get("assistant") and bench.objEngine.objSnapshot.tupPlayers)
    time.sleep(1)
    with bench.objEngine.objProcess.pthLogFile.open("a", encoding="utf-8") as filLog:
        filLog.write("[2027-01-01 22:02:03] [CHAT] <Maverick> Joyeuse, how fast do I learn here?\n")
        filLog.write("[2027-01-01 22:02:04] [CHAT] <Stranger> Joyeuse, and me?\n")
    until(lambda: lstSaid, 10)
    time.sleep(0.5)
    assert lstSaid == ["Joyeuse: Twice as fast."] and lstAsked[0][3] == "how fast do I learn here?"
    strFacts = "\n".join(lstAsked[0][1])
    assert "Game: Palworld" in strFacts and "Maverick" not in strFacts
    strPassword = bench.objEngine.objWorld.raw()["AdminPassword"].strip('"')
    assert strPassword and strPassword not in strFacts and ": 2.0" in strFacts


# Who thinks


class _Home(BaseHTTPRequestHandler):
    """An AI program at home."""

    lstAsked: ClassVar[list[Any]] = []

    def _say(self, dicSaid: dict) -> None:
        """Answers with JSON."""
        bytSaid = json.dumps(dicSaid).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(bytSaid)))
        self.end_headers()
        self.wfile.write(bytSaid)

    def do_GET(self) -> None:
        """Its models."""
        self._say({"data": [{"id": "qwen"}, {"id": "llama"}]})

    def do_POST(self) -> None:
        """An answer, after thinking aloud."""
        dicAsked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.lstAsked.append((self.path, dicAsked))
        self._say({"choices": [{"message": {"content": "<think>hm</think>At five."}}]})

    def log_message(self, *_tupAll: Any) -> None:
        """Says nothing."""


def test_a_program_at_home(bench) -> None:
    """It is found without a key, and only in the own network without encryption."""
    objHome = ThreadingHTTPServer(("127.0.0.1", 0), _Home)
    Thread(target=objHome.serve_forever, daemon=True).start()
    objOptions = bench.objEngine.settings.objAssistant
    objOptions.strMind, objOptions.strAddress = "home", f"127.0.0.1:{objHome.server_port}"
    assert thinking.models(bench.objEngine) == ["llama", "qwen"]
    assert thinking.think(bench.objEngine, "Order", ["Fact"], [("a", "b")], "When?") == "At five."
    strPath, dicAsked = _Home.lstAsked[-1]
    assert strPath == "/v1/chat/completions" and dicAsked["model"] == "llama"
    assert [dicOne["role"] for dicOne in dicAsked["messages"]] == ["system", "user", "assistant", "user"]
    assert "Fact" in dicAsked["messages"][0]["content"]
    objHome.shutdown()
    with pytest.raises(thinking.ThinkError, match="does not answer"):
        thinking.models(bench.objEngine)
    objOptions.strAddress = "http://8.8.8.8/v1"
    with pytest.raises(thinking.ThinkError, match="https"):
        thinking.models(bench.objEngine)


def test_a_service_with_a_key(bench, monkeypatch) -> None:
    """Claude has a language of its own. The key goes into the head of the question and nowhere else."""
    lstAsked: list[tuple] = []

    def fetch(strUrl: str, **dicMore: Any) -> Any:
        """Claude, or the others."""
        lstAsked.append((strUrl, dicMore))
        return {"content": [{"type": "text", "text": "Hi."}], "choices": [{"message": {"content": "Hi."}}]}

    monkeypatch.setattr(thinking, "fetch_json", fetch)
    objOptions = bench.objEngine.settings.objAssistant
    objOptions.strModel = "some"
    for objMind in thinking.MINDS:
        objOptions.strMind = objMind.strId
        bench.objEngine.objSecrets.set(objMind.secret, "")
        with pytest.raises(thinking.ThinkError, match="key"):
            thinking.think(bench.objEngine, "Order", [], [], "Hi")
        bench.objEngine.objSecrets.set(objMind.secret, "KEY")
        assert thinking.think(bench.objEngine, "Order", [], [], "Hi") == "Hi."
        strUrl, dicMore = lstAsked[-1]
        assert strUrl.startswith(objMind.strUrl) and "KEY" in json.dumps(dicMore["dicHeaders"])
        assert "KEY" not in strUrl + json.dumps(dicMore["varBody"])
        bench.objEngine.objSecrets.set(objMind.secret, "")
    assert lstAsked[0][1]["varBody"]["system"].startswith("Order")


def test_joyeuse_on_the_website(bench, monkeypatch) -> None:
    """The question goes there, and the answer is fetched as soon as she has thought."""
    lstSent: list[dict] = []
    lstAnswers = [{"thought": 7}, {"wait": True}, {"said": "At five."}, {"no": "Those were all for today."}]

    def post(_strUrl: str, dicBody: dict, *_tupMore: Any) -> Any:
        """One signed answer after the other."""
        lstSent.append(dicBody)
        return SimpleNamespace(dicSaid=lstAnswers.pop(0))

    monkeypatch.setattr(remote, "_post", post)
    monkeypatch.setattr(thinking.account, "signed_in", lambda _objEngine: True)
    monkeypatch.setattr(thinking.account, "token", lambda _objEngine, _strKind: "TOKEN")
    monkeypatch.setattr(thinking.time, "sleep", lambda _dblSeconds: None)
    assert thinking.think(bench.objEngine, "Order", ["Fact"], [("a", "b")], "When?") == "At five."
    assert lstSent[0]["think"] == {"text": "When?", "facts": ["Fact"], "before": [["a", "b"]], "talk": False}
    assert lstSent[1]["thought"] == 7
    with pytest.raises(thinking.ThinkError, match="all for today"):
        thinking.think(bench.objEngine, "Order", [], [], "When?")


def test_the_page(bench, window, monkeypatch) -> None:
    """Only what belongs to whoever thinks is there, and a question can be tried without a game."""
    from conftest import spin

    bench.enable("assistant")
    until(lambda: bench.objEngine.objFeatures.get("assistant"))
    monkeypatch.setattr(thinking, "think", lambda *_tupAll, **_dicMore: "At five.")
    monkeypatch.setattr(thinking, "models", lambda _objEngine: ["big", "small"])
    window.open("bot")
    wgtOwn, objOptions = window.page.wgtAssistant, bench.objEngine.settings.objAssistant
    assert not wgtOwn.frmHome.isVisibleTo(wgtOwn) and not wgtOwn.frmModel.isVisibleTo(wgtOwn)
    objOptions.strMind = "home"
    wgtOwn._another(None)
    assert wgtOwn.frmHome.isVisibleTo(wgtOwn.pnlForm.pnlInside)
    wgtOwn._look()
    spin(lambda: wgtOwn.cboModel.count() == 3)
    wgtOwn.cboModel.setCurrentIndex(2)
    assert objOptions.strModel == "small"
    wgtOwn.txtNotes.setPlainText("Be kind.")
    assert objOptions.strNotes == "Be kind."
    wgtOwn.txtTry.setText("When?")
    wgtOwn._try()
    spin(lambda: wgtOwn.lblSaid.text() == "At five.")
