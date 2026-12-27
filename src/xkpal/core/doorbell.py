"""Lets the browser come back to this app after somebody signed in on the website.

It listens on this computer only, for a few minutes, and understands one address. The call proves nothing and carries
nothing: it is only a sign to ask the website right away instead of a few seconds later.
"""

from __future__ import annotations

import logging
import socketserver
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

logApp = logging.getLogger(__name__)

PATH = "/signed-in"
PAGE = b"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Signed in</title>
<style>
  :root { color-scheme: light dark }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center;
         font: 17px/1.5 system-ui, sans-serif; text-align: center }
  h1 { font-size: 28px; margin: 0 0 8px }
  p { margin: 0; opacity: .7 }
</style>
<main>
  <h1>You are signed in</h1>
  <p>You can close this tab.</p>
</main>
</html>
"""
HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Content-Length": str(len(PAGE)),
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class _Server(ThreadingHTTPServer):
    """Python's own server, without the question for this computer's name, which can take seconds on a Mac."""

    daemon_threads = True

    def server_bind(self) -> None:
        """Takes a port and remembers which one."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]


class Doorbell:
    """Waits for the browser at a free port of this computer."""

    def __init__(self, fncRang: Callable[[], None]) -> None:
        """Starts to listen. ``fncRang`` is called from another thread, once."""
        objBell = self
        self._fncRang = fncRang
        self._lckOnce = threading.Lock()
        self._blnRang = False

        class Handler(BaseHTTPRequestHandler):
            """Answers one address, and nothing else."""

            timeout = 5
            server_version = "xKiller"
            sys_version = ""

            def do_GET(self) -> None:
                """Says thank you, then rings."""
                if self.path != PATH:
                    self.send_error(404)
                    return
                self.send_response(200)
                for strName, strValue in HEADERS.items():
                    self.send_header(strName, strValue)
                self.end_headers()
                self.wfile.write(PAGE)
                objBell._ring()

            def log_message(self, *_tupWords: object) -> None:
                """Keeps the black window quiet."""

        self._objServer = _Server(("127.0.0.1", 0), Handler)
        self.intPort: int = self._objServer.server_port
        threading.Thread(target=self._objServer.serve_forever, args=(0.2,), name="doorbell", daemon=True).start()

    def _ring(self) -> None:
        """Passes the sign on, the first time only."""
        with self._lckOnce:
            if self._blnRang:
                return
            self._blnRang = True
        self._fncRang()

    def close(self) -> None:
        """Stops listening. The caller does not have to wait for it."""
        threading.Thread(target=self._end, name="doorbell-end", daemon=True).start()

    def _end(self) -> None:
        """Ends the server and gives the port back."""
        self._objServer.shutdown()
        self._objServer.server_close()


def open_bell(fncRang: Callable[[], None]) -> Doorbell | None:
    """A doorbell, or None when this computer does not allow one. Signing in then works without it."""
    try:
        return Doorbell(fncRang)
    except OSError:
        logApp.info("The browser cannot come back to this app", exc_info=True)
        return None
