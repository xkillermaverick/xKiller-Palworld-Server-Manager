"""A stand-in for the website, over real HTTPS, that follows its agreement about signing in, keys and remote control."""

from __future__ import annotations

import json
import shutil
import ssl
import subprocess
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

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
        self.dicKey = {"offline_days": 0, "warning": ""}
        self.dicSettings: dict = {"newest": "2.0.0", "logo": None, "free": {}}
        self.bytLogo = b""
        objSite = self

        class Handler(BaseHTTPRequestHandler):
            """Answers the app."""

            def do_GET(self) -> None:
                """The switches and the logo, which are asked without a token."""
                strName = self.path.removeprefix("/api/")
                objSite.lstReceived.append((strName, {}))
                self._send(objSite.bytLogo if strName == "logo" else objSite.dicSettings, strName)

            def do_POST(self) -> None:
                """Remembers what was sent and answers as the test wants."""
                varBody = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                strName = self.path.removeprefix("/api/")
                objSite.lstReceived.append((strName, varBody))
                self._send(objSite.answer(strName, varBody), strName)

            def _send(self, varReply: dict | bytes, strName: str) -> None:
                """Sends the answer, or the error the test wants."""
                intCode = objSite.dicStatus.get(strName, 200)
                if intCode != 200:
                    varReply = {"error": objSite.dicErrors[strName]} if strName in objSite.dicErrors else {}
                bytData = varReply if isinstance(varReply, bytes) else json.dumps(varReply).encode()
                self.send_response(intCode)
                if intCode == 302:
                    self.send_header("Location", f"{objSite.strBase}/elsewhere")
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
            case "activate":
                return {"token": KEY_TOKEN, **self.dicKey}
            case "activate/look":
                return {"ok": True, **self.dicKey}
            case "report":
                assert dicBody["token"] == TOKEN
                return {"every": self.intEvery, "orders": self.lstOrders}
        return {}

    def named(self, strName: str) -> list[dict]:
        """Everything that was sent to one address."""
        return [dicBody for strAsked, dicBody in self.lstReceived if strAsked == strName]

    def close(self) -> None:
        """Stops answering."""
        self.objServer.shutdown()
        self.objServer.server_close()
