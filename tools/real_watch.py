"""Knocks on the control ports of a real server the wrong way, and shows what the server writes about it."""

import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import psutil
from realbench import RealBench

from xkpal.core import rcon
from xkpal.core.rest import RestClient, RestError

objBench = RealBench(Path(sys.argv[1]))
objEngine = objBench.objEngine


def ports() -> dict[str, int]:
    """The control ports as the settings file has them."""
    dicValues = objEngine.objWorld.raw()
    return {"REST": int(dicValues["RESTAPIPort"]), "RCON": int(dicValues["RCONPort"])}


def seen(strWhat: str) -> None:
    """Prints what the server added to its log, and who is connected to its control ports."""
    time.sleep(3)
    strText = objEngine.objProcess.pthLogFile.read_text(encoding="utf-8", errors="replace")
    print(f"--- After {strWhat}:\n{strText[seen.intRead :]}", flush=True)
    seen.intRead = len(strText)
    try:
        for objLink in psutil.net_connections("tcp"):
            if objLink.laddr and objLink.laddr.port in ports().values():
                print("   ", objLink.laddr, objLink.raddr, objLink.status, objLink.pid)
    except psutil.Error as excError:
        print("Connections cannot be listed:", excError)


seen.intRead = 0

try:
    objBench.install(objBench.pthFolder / "server")
    objEngine.change_world_settings({"RCONEnabled": "True"})
    objBench.start()
    dicPorts = ports()
    seen("the start")
    for strPassword in ("wrong", "", "admin"):
        try:
            RestClient(dicPorts["REST"], strPassword).players()
        except RestError as excError:
            print("REST said:", excError)
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{dicPorts['REST']}/v1/api/info", timeout=5)
    except urllib.error.HTTPError as excError:
        print("REST without a name said:", excError)
    seen("wrong passwords for REST")
    for strPassword in ("wrong", "", "admin"):
        try:
            print("RCON said:", rcon.run(dicPorts["RCON"], strPassword, "Info"))
        except rcon.RconError as excError:
            print("RCON said:", excError)
    seen("wrong passwords for RCON")
    print("RCON said:", objEngine.run_command("Info"))
    seen("the right password for RCON")
    for strName, intPort in dicPorts.items():
        with socket.create_connection(("127.0.0.1", intPort), 5) as sckLink:
            sckLink.sendall(b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03" + b"x" * 60)
            seen(f"words that make no sense for {strName}")
    lstLinks = [socket.create_connection(("127.0.0.1", dicPorts["RCON"]), 5) for _ in range(40)]
    seen("40 connections to RCON at once")
    for sckLink in lstLinks:
        sckLink.close()
    prcServer = objEngine.objProcess.find()
    print("Programs the server started:", [prcOther.name() for prcOther in prcServer.children(recursive=True)])
    print("Started by:", prcServer.parent() and prcServer.parent().name(), "as", prcServer.name())
    objBench.stop()
    print("Everything worked.")
finally:
    objBench.close()
