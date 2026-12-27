"""A stand-in for the Palworld server, for tests on machines without the real one.

``build`` lays out a server folder whose program is a copy of Python. The app starts it with
``Pal`` as the first argument, so Python runs ``Pal/__main__.py``, which is this file's code.
It follows Pocketpair's documented REST API and rewrites its settings file when it closes.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

PROGRAM = r"""
import base64, json, os, signal, socketserver, struct, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re

root = Path.cwd()
saved = root / "Pal" / "Saved"
config = saved / "Config" / "LinuxServer"
ini = config / "PalWorldSettings.ini"
text = ini.read_text() if ini.exists() else ""
def value(name, other=""):
    found = re.search(name + r'=("[^"]*"|[^,)]*)', text)
    return found[1].strip('"') if found else other
world = saved / "SaveGames" / "0" / "0123456789ABCDEF0123456789ABCDEF"
(world / "Players").mkdir(parents=True, exist_ok=True)
user = config / "GameUserSettings.ini"
config.mkdir(parents=True, exist_ok=True)
if not user.exists():
    user.write_text("[/Script/Pal.PalGameLocalSettings]\nDedicatedServerName=%s\n" % world.name)
def save():
    (world / "Level.sav").write_bytes(b"PlM1" + os.urandom(2048))
    (world / "Players" / "00000000000000000000000000000001.sav").write_bytes(os.urandom(256))
save()
players = json.loads((root / "players.json").read_text()) if (root / "players.json").exists() else []
said = root / "said.txt"
print("Setting breakpad minidump AppID = 2394010", flush=True)
print("Game version is v1.0.0-standin", " ".join(sys.argv[1:]), flush=True)
began = time.time()
def finish(code=0):
    if text:
        ini.write_text(text)
    os._exit(code)
class Handler(BaseHTTPRequestHandler):
    def reply(self, body, code=200):
        while (root / "frozen").exists(): time.sleep(0.1)
        data = json.dumps(body).encode() if body is not None else b"OK"
        self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def allowed(self):
        wanted = "Basic " + base64.b64encode(("admin:" + value("AdminPassword")).encode()).decode()
        if self.headers.get("Authorization") == wanted:
            return True
        self.reply({}, 401); return False
    def do_GET(self):
        if not self.allowed(): return
        name = self.path.rsplit("/", 1)[1]
        if name == "info": self.reply({"version": "v1.0.0-standin", "servername": value("ServerName"), "description": "", "worldguid": world.name})
        elif name == "metrics": self.reply({"serverfps": 58, "currentplayernum": len(players), "serverframetime": 16.9, "maxplayernum": 32, "uptime": int(time.time() - began), "basecampnum": 3, "days": 41})
        elif name == "players": self.reply({"players": players})
        elif name == "game-data" and "-enable-gamedata-api" in sys.argv:
            actors = [{"Type": "PalBox", "GuildName": "xKiller Clan", "GuildID": "1", "LocationX": -320000.0, "LocationY": 210000.0},
                      {"Type": "PalBox", "GuildName": "Night Shift", "GuildID": "2", "LocationX": 20000.0, "LocationY": -120000.0}]
            actors += [{"Type": "Character", "UnitType": "Player", "NickName": p["name"], "level": p["level"], "LocationX": p["location_x"], "LocationY": p["location_y"]} for p in players]
            self.reply({"Time": "", "FPS": 58.0, "ActorData": actors})
        else: self.reply({}, 404)
    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(size) or b"{}")
        if not self.allowed(): return
        name = self.path.rsplit("/", 1)[1]
        if name == "announce": said.open("a").write(body["message"] + "\n")
        if name == "save": save()
        if name == "kick":
            players[:] = [p for p in players if p["userId"] != body["userid"]]
        if name in ("ban", "unban"): said.open("a").write(name + " " + body["userid"] + "\n")
        self.reply(None)
        if name == "shutdown":
            save(); threading.Timer(0.3, finish).start()
        if name == "stop": threading.Timer(0.1, finish).start()
    def log_message(self, *a): pass
class Rcon(socketserver.BaseRequestHandler):
    def handle(self):
        while size := self.request.recv(4):
            body = self.request.recv(struct.unpack("<i", size)[0])
            number, kind = struct.unpack("<ii", body[:8]); words = body[8:].rstrip(b"\0").decode()
            if kind == 3: number, kind, words = (number if words == value("AdminPassword") else -1), 2, ""
            else: said.open("a").write("rcon " + words + "\n"); kind, words = 0, "Did " + words
            data = struct.pack("<ii", number, kind) + words.encode() + b"\0\0"
            self.request.sendall(struct.pack("<i", len(data)) + data)
if value("RCONEnabled").lower() == "true":
    threading.Thread(target=socketserver.ThreadingTCPServer(("127.0.0.1", int(value("RCONPort"))), Rcon).serve_forever, daemon=True).start()
signal.signal(signal.SIGINT, lambda *a: (save(), finish(0)))
if value("RESTAPIEnabled").lower() == "true":
    ThreadingHTTPServer(("127.0.0.1", int(value("RESTAPIPort", "8212"))), Handler).serve_forever()
while True:
    time.sleep(1)
"""

DEFAULTS = """; This configuration file is a sample of the default server settings.
[/Script/Pal.PalGameWorldSettings]
OptionSettings=(Difficulty=None,ServerName="Default Palworld Server",ServerPassword="",AdminPassword="",RESTAPIEnabled=False,RESTAPIPort=8212)
"""


def build(root: Path) -> Path:
    binaries = root / "Pal" / "Binaries" / "Linux"
    binaries.mkdir(parents=True)
    shutil.copy2(Path(sys.executable).resolve(), binaries / "PalServer-Linux-Shipping")
    # Tells the copied Python where its standard library is.
    (binaries / "pyvenv.cfg").write_text(f"home = {Path(sys.base_prefix) / 'bin'}\n")
    (root / "PalServer.sh").write_text("#!/bin/sh\n")
    (root / "DefaultPalWorldSettings.ini").write_text(DEFAULTS)
    (root / "Pal" / "__main__.py").write_text(PROGRAM)
    return root
