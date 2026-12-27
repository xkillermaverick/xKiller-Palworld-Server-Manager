"""A stand-in for the website, over real HTTPS, that follows the agreement for the key and remote control."""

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
TOKEN = "token-" + "x" * 40


class Site:
    def __init__(self, folder: Path) -> None:
        openssl = shutil.which("openssl")
        assert openssl
        certificate, private = folder / "site.pem", folder / "site.key"
        names = ["-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost"]
        command = [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", *names]
        subprocess.run([*command, "-keyout", str(private), "-out", str(certificate)], check=True, capture_output=True)
        self.received: list[tuple[str, dict]] = []
        self.orders: list[dict] = []
        self.status: dict[str, int] = {}
        self.every = 5
        self.answer: dict | None = None
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                name = self.path.rsplit("/", 1)[1]
                site.received.append((name, body))
                code = site.status.get(name, 200)
                reply = {}
                if code == 200 and name == "activate":
                    reply = site.answer or {"token": TOKEN, "account": "xKiller", "every": site.every}
                elif code == 200 and name == "report":
                    if body["token"] != TOKEN:
                        code = 401
                    reply = {"every": site.every, "orders": site.orders}
                data = json.dumps(reply).encode()
                self.send_response(code)
                if code == 302:
                    self.send_header("Location", f"{site.base}/elsewhere")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate, private)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.base = f"https://localhost:{self.server.server_port}/api"
        trust = ssl.create_default_context(cafile=str(certificate))
        self.trust = urllib.request.HTTPSHandler(context=trust)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def named(self, name: str) -> list[dict]:
        return [body for asked, body in self.received if asked == name]

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
