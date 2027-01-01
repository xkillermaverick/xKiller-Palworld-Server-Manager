"""A stand-in for the website, over real HTTPS, that follows its agreement about signing in, keys and remote control."""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
import ssl
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

# There is no such package for every computer the app runs on, an Intel Mac for example.
Ed25519PrivateKey = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519").Ed25519PrivateKey

KEY = "7KQ2M-XH4PD-9RTWA-C6VBN-E3FGJ"
CODE = "7KQ2-MXH4"
# What the app gets for signing in, for a product key, and for a code that waits.
TOKEN = "token-" + "x" * 40
KEY_TOKEN = "key-token-" + "k" * 40
TICKET = "ticket-" + "s" * 40


class Site:
    """The website, with its answers under control of the test."""

    def __init__(self, pthFolder: Path) -> None:
        """Makes a certificate for localhost and starts to answer."""
        strOpenssl = shutil.which("openssl")
        assert strOpenssl
        pthCertificate, pthPrivate = pthFolder / "site.pem", pthFolder / "site.key"
        lstNames = ["-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost"]
        lstCommand = [strOpenssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", *lstNames]
        subprocess.run(
            [*lstCommand, "-keyout", str(pthPrivate), "-out", str(pthCertificate)], check=True, capture_output=True
        )
        self.lstReceived: list[tuple[str, dict]] = []
        self.lstOrders: list[dict] = []
        self.dicStatus: dict[str, int] = {}
        self.dicErrors: dict[str, str] = {}
        self.intEvery = 5
        self.blnSaidYes = False
        self.dicMe = {"account": "xKiller", "active": True, "offline_days": 0, "warning": "", "remote": True}
        self.bytFace = b""
        self.dicKey = {"offline_days": 0, "warning": ""}
        self.strVerdict, self.strBlockedBy = "none", "install"
        self.strWhy, self.blnRefused = "", False
        self.lstCleared: list[str] = []
        self.dicTickets: dict[str, str] = {}
        self.dicSettings: dict = {"newest": "2.0.0", "logo": None, "free": {}, "activation": True}
        self.bytLogo = b""
        # What GitHub saw when it looked at the website.
        self.dicOutside: dict = {}
        # Pictures of messages by their SHA-256, and if the website says when nothing changed.
        self.dicPictures: dict[str, bytes] = {}
        self.blnMarks = False
        # How often it had nothing new to say.
        self.intEmpty = 0
        self.objSecret = Ed25519PrivateKey.generate()
        # What a false website would get wrong: the answer after it was signed, as the test changes it.
        self.fncTamper = lambda dicAnswer: dicAnswer
        objSite = self

        class Handler(BaseHTTPRequestHandler):
            """Answers the app."""

            def do_GET(self) -> None:
                """The switches and the logo, which are asked without a token."""
                strName = self.path.removeprefix("/api/")
                objSite.lstReceived.append((strName, {}))
                if strName == "outside":
                    return self._send(objSite.dicOutside, strName)
                if strName.startswith("picture/"):
                    return self._send(objSite.dicPictures.get(strName.partition("/")[2], b""), strName)
                if strName == "logo":
                    return self._send(objSite.bytLogo, strName)
                if objSite.blnMarks and self.headers.get("If-None-Match") == objSite.mark:
                    objSite.intEmpty += 1
                    return self._send(b"", strName, 304)
                return self._send(objSite.signed(strName, objSite.dicSettings), strName)

            def do_POST(self) -> None:
                """Remembers what was sent and answers as the test wants."""
                varBody = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                strName = self.path.removeprefix("/api/")
                objSite.lstReceived.append((strName, varBody))
                dicAnswer = objSite.answer(strName, varBody)
                self._send(objSite.signed(strName, {**dicAnswer, "once": varBody["once"]}), strName)

            def _send(self, varReply: dict | bytes, strName: str, intCode: int = 0) -> None:
                """Sends the answer, or the error the test wants."""
                intCode = (
                    intCode
                    or objSite.dicStatus.get(strName)
                    or (isinstance(varReply, dict) and varReply.get("status"))
                    or 200
                )
                if intCode not in (200, 304):
                    varReply = {"error": objSite.dicErrors[strName]} if strName in objSite.dicErrors else {}
                bytData = varReply if isinstance(varReply, bytes) else json.dumps(varReply).encode()
                self.send_response(intCode)
                if intCode == 302:
                    self.send_header("Location", f"{objSite.strBase}/elsewhere")
                if objSite.blnMarks:
                    self.send_header("ETag", objSite.mark)
                self.send_header("Content-Length", str(len(bytData)))
                self.end_headers()
                self.wfile.write(bytData)

            def log_message(self, *_: object) -> None:
                """Keeps the tests quiet."""
                pass

        self.objServer = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        objContext = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        objContext.minimum_version = ssl.TLSVersion.TLSv1_2
        objContext.load_cert_chain(pthCertificate, pthPrivate)
        self.objServer.socket = objContext.wrap_socket(self.objServer.socket, server_side=True)
        self.strBase = f"https://localhost:{self.objServer.server_port}/api"
        objTrust = ssl.create_default_context(cafile=str(pthCertificate))
        self.objTrust = urllib.request.HTTPSHandler(context=objTrust)
        threading.Thread(target=self.objServer.serve_forever, daemon=True).start()

    @property
    def strPublic(self) -> str:
        """The half of its key that the app knows."""
        return self.objSecret.public_key().public_bytes_raw().hex()

    @property
    def mark(self) -> str:
        """What a web server sends along with a file, so that the next question can name it."""
        return f'"{hashlib.sha256(json.dumps(self.dicSettings).encode()).hexdigest()[:16]}"'

    def signed(self, strName: str, dicAnswer: dict) -> dict:
        """The answer the way the website sends it. The plain fields beside it are for versions before 3.2.0."""
        strText = json.dumps({"at": int(time.time()), **dicAnswer})
        bytSignature = self.objSecret.sign(f"{strName}\n{strText}".encode())
        return self.fncTamper({**dicAnswer, "signed": strText, "signature": base64.b64encode(bytSignature).decode()})

    def answer(self, strName: str, dicBody: dict) -> dict:
        """What the real website would say."""
        match strName:
            case "pair":
                return {
                    "code": CODE,
                    "ticket": TICKET,
                    "open": f"https://xkillerclan.com/#/pair/{CODE}",
                    "every": 2,
                    "seconds": 600,
                }
            case "pair/look":
                return {"state": "paired", "token": TOKEN, **self.dicMe} if self.blnSaidYes else {"state": "wait"}
            case "me":
                return self.dicMe
            case "face":
                return {"face": self.dicMe["card"]["face"], "data": base64.b64encode(self.bytFace).decode()}
            case "activate":
                return {"token": KEY_TOKEN, **self.dicKey}
            case "activate/look":
                return {"ok": True, **self.dicKey}
            case "use":
                if dicBody.get("ticket", "") != self.dicTickets.get(dicBody["install"], ""):
                    return {"status": 409}
                strTicket = self.dicTickets.setdefault(dicBody["install"], f"ticket-of-{dicBody['install']}")
                return {
                    "verdict": self.strVerdict,
                    "cleared": self.lstCleared,
                    "by": self.strBlockedBy,
                    "why": self.strWhy,
                    "refused": self.blnRefused,
                    "ticket": strTicket,
                }
            case "report":
                assert dicBody["token"] == TOKEN
                return {"every": self.intEvery, "orders": self.lstOrders}
        return {}

    def named(self, strName: str) -> list[dict]:
        """Everything that was sent to one address, without the number that every question carries."""
        return [
            {strKey: varValue for strKey, varValue in dicBody.items() if strKey != "once"}
            for strAsked, dicBody in self.lstReceived
            if strAsked == strName
        ]

    def close(self) -> None:
        """Stops answering."""
        self.objServer.shutdown()
        self.objServer.server_close()
