"""A stand-in for the website, over real HTTPS, that follows the agreement for the pair code and remote control."""

from __future__ import annotations

import json
import shutil
import ssl
import subprocess
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CODE = "7KQ2M-XH4PD-9RTWA-C6VBN-E3FGJ"
TOKEN = "token-" + "x" * 40
SECRET = "secret-" + "s" * 40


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
        self.intEvery = 5
        self.blnSaidYes = False
        self.dicAnswer: dict | None = None
        objSite = self

        class Handler(BaseHTTPRequestHandler):
            """Answers the app."""

            def do_POST(self) -> None:
                """Remembers what was sent and answers as the test wants."""
                varBody = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                strName = self.path.rsplit("/", 1)[1]
                objSite.lstReceived.append((strName, varBody))
                intCode = objSite.dicStatus.get(strName, 200)
                dicReply = {}
                if intCode == 200 and strName == "activate":
                    dicReply = objSite.dicAnswer or {"token": TOKEN, "account": "xKiller", "every": objSite.intEvery}
                elif intCode == 200 and strName == "sign-in":
                    dicReply = {"id": SECRET, "code": "7KQ2-MXH4", "expires": 600, "every": 2}
                elif intCode == 200 and strName == "check":
                    dicReply = {"token": TOKEN, "account": "xKiller"} if objSite.blnSaidYes else {"waiting": True}
                elif intCode == 200 and strName == "report":
                    if varBody["token"] != TOKEN:
                        intCode = 401
                    dicReply = {"every": objSite.intEvery, "orders": objSite.lstOrders}
                bytData = json.dumps(dicReply).encode()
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
        objContext.load_cert_chain(pthCertificate, pthPrivate)
        self.objServer.socket = objContext.wrap_socket(self.objServer.socket, server_side=True)
        self.strBase = f"https://localhost:{self.objServer.server_port}/api"
        objTrust = ssl.create_default_context(cafile=str(pthCertificate))
        self.objTrust = urllib.request.HTTPSHandler(context=objTrust)
        threading.Thread(target=self.objServer.serve_forever, daemon=True).start()

    def named(self, strName: str) -> list[dict]:
        """Everything that was sent to one address."""
        return [dicBody for strAsked, dicBody in self.lstReceived if strAsked == strName]

    def close(self) -> None:
        """Stops answering."""
        self.objServer.shutdown()
        self.objServer.server_close()
