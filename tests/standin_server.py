"""The program that plays the Palworld server in the tests.

``standin.build`` copies this file into a server folder as ``Pal/__main__.py``. It answers like Pocketpair's
documented REST API and RCON, saves a world, and writes its settings file again when it closes.
Files the tests use to steer it: ``players.json`` says who is online, and while ``frozen`` exists nothing is answered.
With ``crash.json`` it falls over like the real one, with the report and the code that are in there.
Everything it was told to do is written to ``said.txt``. When it is started with PalDefender loaded, it also plays
PalDefender: it completes its settings file, reads it again when asked, and refuses anyone without a key.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import signal
import socketserver
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

ROOT = Path.cwd()
SAVED = ROOT / "Pal" / "Saved"
CONFIG = SAVED / "Config" / "LinuxServer"
SETTINGS_FILE = CONFIG / "PalWorldSettings.ini"
SETTINGS_TEXT = SETTINGS_FILE.read_text() if SETTINGS_FILE.exists() else ""
# Like the game: one text without its quotation marks, and none of the settings count.
BROKEN = re.search(r'(Name|Password|Description)=[^",)]*[ ]', SETTINGS_TEXT) is not None
WORLD = SAVED / "SaveGames" / "0" / "0123456789ABCDEF0123456789ABCDEF"
SAID = ROOT / "said.txt"
VERSION = "v1.0.0-standin"
STARTED = time.time()
BASES = [
    {"Type": "PalBox", "GuildName": "xKiller Clan", "GuildID": "1", "LocationX": -320000.0, "LocationY": 210000.0},
    {"Type": "PalBox", "GuildName": "Night Shift", "GuildID": "2", "LocationX": 20000.0, "LocationY": -120000.0},
]
# The kinds of messages in Valve's RCON protocol.
RCON_ANSWER, RCON_SIGNED_IN, RCON_SIGN_IN = 0, 2, 3


def value(strName: str, strOther: str = "") -> str:
    """One setting from the settings file."""
    if BROKEN:
        return strOther
    mchFound = re.search(strName + r'=("[^"]*"|[^,)]*)', SETTINGS_TEXT)
    return mchFound[1].strip('"') if mchFound else strOther


def note(strWords: str) -> None:
    """Writes down what the server was told to do."""
    with SAID.open("a") as filStream:
        filStream.write(strWords + "\n")


def save() -> None:
    """Saves a world that is different every time."""
    (WORLD / "Level.sav").write_bytes(b"PlM1" + os.urandom(2048))
    (WORLD / "Players" / "00000000000000000000000000000001.sav").write_bytes(os.urandom(256))


def finish() -> None:
    """Closes like the real server, which writes its old settings back."""
    if SETTINGS_TEXT:
        SETTINGS_FILE.write_text(SETTINGS_TEXT)
    os._exit(0)


class Handler(BaseHTTPRequestHandler):
    """The REST API."""

    lstPlayers: ClassVar[list[dict]] = []
    intPlayersOf = -1  # When the file they come from was written.

    def reply(self, varBody: object, intCode: int = 200) -> None:
        """Answers with JSON, or with OK when there is nothing to say."""
        while (ROOT / "frozen").exists():
            time.sleep(0.1)
        bytData = b"OK" if varBody is None else json.dumps(varBody).encode()
        self.send_response(intCode)
        self.send_header("Content-Length", str(len(bytData)))
        self.end_headers()
        self.wfile.write(bytData)

    def allowed(self) -> bool:
        """Checks the admin password."""
        strSecret = base64.b64encode(f"admin:{value('AdminPassword')}".encode()).decode()
        if self.headers.get("Authorization") == f"Basic {strSecret}":
            return True
        self.reply({}, 401)
        return False

    def do_GET(self) -> None:
        """Questions about the server."""
        if not self.allowed():
            return
        look_who_is_online()
        match self.path.rsplit("/", 1)[1]:
            case "info":
                strName = value("ServerName")
                self.reply({"version": VERSION, "servername": strName, "description": "", "worldguid": WORLD.name})
            case "metrics":
                dicNumbers = {"serverfps": 58, "serverframetime": 16.9, "maxplayernum": 32, "basecampnum": 3, "days": 41}
                dicNumbers["currentplayernum"] = len(self.lstPlayers)
                dicNumbers["uptime"] = int(time.time() - STARTED)
                self.reply(dicNumbers)
            case "players":
                self.reply({"players": self.lstPlayers})
            case "game-data" if "-enable-gamedata-api" in sys.argv:
                self.reply(
                    {"Time": "", "FPS": 58.0, "ActorData": BASES + [self.actor(dicPlayer) for dicPlayer in self.lstPlayers]}
                )
            case _:
                self.reply({}, 404)

    @staticmethod
    def actor(dicPlayer: dict) -> dict:
        """A player the way the map data describes one."""
        return {
            "Type": "Character",
            "UnitType": "Player",
            "NickName": dicPlayer["name"],
            "level": dicPlayer["level"],
            "LocationX": dicPlayer["location_x"],
            "LocationY": dicPlayer["location_y"],
        }

    def do_POST(self) -> None:
        """Orders to the server."""
        dicBody = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if not self.allowed():
            return
        strOrder = self.path.rsplit("/", 1)[1]
        if strOrder == "announce":
            note(dicBody["message"])
        elif strOrder in ("save", "shutdown"):
            save()
        elif strOrder == "kick":
            self.lstPlayers[:] = [dicPlayer for dicPlayer in self.lstPlayers if dicPlayer["userId"] != dicBody["userid"]]
        elif strOrder in ("ban", "unban"):
            if strOrder == "ban":
                self.lstPlayers[:] = [dicPlayer for dicPlayer in self.lstPlayers if dicPlayer["userId"] != dicBody["userid"]]
            note(f"{strOrder} {dicBody['userid']}")
            # The real server writes its own number for the player after the ID.
            pthList = ROOT / "Pal" / "Saved" / "SaveGames" / "banlist.txt"
            lstLines = pthList.read_text().splitlines() if pthList.exists() else []
            lstLines = [strLine for strLine in lstLines if not strLine.startswith(f"{dicBody['userid']},")]
            if strOrder == "ban":
                lstLines.append(f"{dicBody['userid']},87333EC7000000000000000000000000")
            pthList.write_text("".join(f"{strLine}\n" for strLine in lstLines))
        self.reply(None)
        if strOrder in ("shutdown", "stop"):
            threading.Timer(0.3, finish).start()

    def log_message(self, *_tupWords: object) -> None:
        """Keeps the tests quiet."""


class Rcon(socketserver.BaseRequestHandler):
    """The older way to send commands."""

    def handle(self) -> None:
        """Answers one connection until it closes."""
        while bytSize := self.request.recv(4):
            bytBody = self.request.recv(struct.unpack("<i", bytSize)[0])
            intNumber, intKind = struct.unpack("<ii", bytBody[:8])
            strWords = bytBody[8:].rstrip(b"\0").decode()
            if intKind == RCON_SIGN_IN:
                intNumber = intNumber if strWords == value("AdminPassword") else -1
                intKind, strWords = RCON_SIGNED_IN, ""
            else:
                note(f"rcon {strWords}")
                intKind, strWords = RCON_ANSWER, f"Did {strWords}"
            bytAnswer = struct.pack("<ii", intNumber, intKind) + strWords.encode() + b"\0\0"
            self.request.sendall(struct.pack("<i", len(bytAnswer)) + bytAnswer)


class Guard(BaseHTTPRequestHandler):
    """PalDefender's own connection."""

    PLACE = ROOT / "Pal" / "Binaries" / "Linux" / "PalDefender"
    dicSettings: ClassVar[dict] = {}

    @classmethod
    def read(cls) -> None:
        """Reads the settings. A damaged file is ignored, like the real one does."""
        try:
            cls.dicSettings = json.loads((cls.PLACE / "Config.json").read_text())
        except ValueError:
            print("Config.json is damaged", flush=True)

    @classmethod
    def begin(cls) -> None:
        """Makes what is missing and starts to listen when that is turned on."""
        pthLine = cls.PLACE / "RESTAPI" / "RESTConfig.json"
        pthLine.parent.mkdir(parents=True, exist_ok=True)
        if not pthLine.exists():
            pthLine.write_text(json.dumps({"Enabled": False, "Port": 17993}))
        cls.dicSettings = {"MOTD": ["Hello"], "useWhitelist": False, "somethingNew": 3}
        if (cls.PLACE / "Config.json").exists():
            cls.dicSettings |= json.loads((cls.PLACE / "Config.json").read_text())
        # The real one also resets the welcome messages in a file from another version.
        if cls.dicSettings.get("version") != "9.9":
            cls.dicSettings |= {"version": "9.9", "MOTD": ["Hello"]}
        (cls.PLACE / "Config.json").write_text(json.dumps(cls.dicSettings))
        if (cls.PLACE / "refuse").exists():
            print("PalDefender failed to run on this server.", flush=True)
            if cls.dicSettings.get("exitServerOnStartupFailure", True):
                time.sleep(6)
                os._exit(1)
            return
        print("PalDefender Anti Cheat v9.9 loaded!", flush=True)
        (cls.PLACE / "Logs").mkdir(exist_ok=True)
        (cls.PLACE / "Logs" / "today.log").write_text("[10:00:00][info] loaded\n")
        dicLine = json.loads(pthLine.read_text())
        if dicLine["Enabled"]:
            objServer = ThreadingHTTPServer(("127.0.0.1", dicLine["Port"]), cls)
            threading.Thread(target=objServer.serve_forever, daemon=True).start()

    def reply(self, varBody: object, intCode: int = 200) -> None:
        """Answers with JSON."""
        bytData = json.dumps(varBody).encode()
        self.send_response(intCode)
        self.send_header("Content-Length", str(len(bytData)))
        self.end_headers()
        self.wfile.write(bytData)

    def answer(self) -> None:
        """Checks the key, then does what was asked."""
        dicBody = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        lstKeys = [json.loads(pthKey.read_text())["Token"] for pthKey in (self.PLACE / "RESTAPI" / "Tokens").glob("*.json")]
        if self.headers.get("Authorization", "").removeprefix("Bearer ") not in lstKeys:
            self.reply({"Error": {"Code": 401, "Message": "Who are you?"}}, 401)
            return
        strOrder = self.path.removeprefix("/v1/pdapi/")
        if strOrder == "version":
            self.reply({"Version": {"Version": "9.9"}})
            return
        if strOrder == "ReloadConfig":
            self.read()
            if (self.PLACE / "WhiteList.json").exists():
                note(f"guests {(self.PLACE / 'WhiteList.json').read_text().split()}")
            note(f"guard {json.dumps(self.dicSettings['MOTD'])}")
        else:
            note(f"guard {strOrder} {json.dumps(dicBody)}")
        self.reply({"Success": True})

    def do_GET(self) -> None:
        """Questions."""
        self.answer()

    def do_POST(self) -> None:
        """Orders."""
        self.answer()

    def log_message(self, *_tupWords: object) -> None:
        """Keeps the tests quiet."""


def wait_for_crash() -> None:
    """Falls over as soon as a test asks for it."""
    pthOrder = ROOT / "crash.json"
    while not pthOrder.exists():
        time.sleep(0.1)
    time.sleep(0.1)
    dicOrder = json.loads(pthOrder.read_text())
    pthOrder.unlink()
    print(dicOrder.get("say", ""), flush=True)
    if dicOrder.get("report"):
        pthReport = SAVED / "Crashes" / f"UECC-{os.getpid()}" / "CrashContext.runtime-xml"
        pthReport.parent.mkdir(parents=True)
        pthReport.write_text(dicOrder["report"])
    os._exit(dicOrder["code"])


def look_who_is_online() -> None:
    """Reads the players again, but only when a test wrote others. Someone who was kicked stays away until then."""
    pthPlayers = ROOT / "players.json"
    intWritten = pthPlayers.stat().st_mtime_ns if pthPlayers.exists() else 0
    if intWritten != Handler.intPlayersOf:
        Handler.intPlayersOf = intWritten
        with contextlib.suppress(ValueError):  # Half written, so the file changes once more.
            Handler.lstPlayers = json.loads(pthPlayers.read_text()) if intWritten else []


def main() -> None:
    """Makes the world and answers until it is told to stop."""
    (WORLD / "Players").mkdir(parents=True, exist_ok=True)
    CONFIG.mkdir(parents=True, exist_ok=True)
    pthWhichWorld = CONFIG / "GameUserSettings.ini"
    if not pthWhichWorld.exists():
        pthWhichWorld.write_text(f"[/Script/Pal.PalGameLocalSettings]\nDedicatedServerName={WORLD.name}\n")
    save()
    look_who_is_online()
    print("Setting breakpad minidump AppID = 2394010", flush=True)
    print(f"Game version is {VERSION}", *sys.argv[1:], flush=True)
    if "PalDefender.so" in os.environ.get("LD_PRELOAD", ""):
        Guard.begin()
    threading.Thread(target=wait_for_crash, daemon=True).start()
    signal.signal(signal.SIGINT, lambda *_: (save(), finish()))
    if value("RCONEnabled").lower() == "true":
        objRcon = socketserver.ThreadingTCPServer(("127.0.0.1", int(value("RCONPort"))), Rcon)
        threading.Thread(target=objRcon.serve_forever, daemon=True).start()
    if value("RESTAPIEnabled").lower() == "true":
        ThreadingHTTPServer(("127.0.0.1", int(value("RESTAPIPort", "8212"))), Handler).serve_forever()
    while True:
        time.sleep(1)


if __name__ == "__main__":
    main()
