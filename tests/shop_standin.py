"""Stands in for a website that hands out files."""

from __future__ import annotations

import hashlib
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA = bytes(range(256)) * 8192  # 2 MB
DIGEST = hashlib.sha256(DATA).hexdigest()


class Shop:
    """A small web server that hands out one file, and can misbehave."""

    def __init__(self) -> None:
        """Starts serving."""
        self.lstAsked: list[str] = []
        self.intBreakAfter = 0  # Closes the connection after this many bytes.
        self.intBreaks = 0
        self.dblSlow = 0.0
        self.strMark = '"one"'
        self.bytData = DATA
        objShop = self

        class Handler(BaseHTTPRequestHandler):
            """Answers one request."""

            def log_message(self, *_tupArguments: object) -> None:
                """Stays quiet."""

            def do_GET(self) -> None:
                """Sends the file, or the part that was asked for."""
                if self.path == "/missing":
                    self.send_error(404)
                    return
                strRange = self.headers.get("Range") or ""
                objShop.lstAsked.append(strRange)
                bytData, intFrom = objShop.bytData, 0
                if strRange and self.headers.get("If-Range") == objShop.strMark:
                    intFrom = int(strRange.removeprefix("bytes=").rstrip("-"))
                self.send_response(206 if intFrom else 200)
                self.send_header("Content-Length", str(len(bytData) - intFrom))
                if objShop.strMark:
                    self.send_header("ETag", objShop.strMark)
                self.end_headers()
                intSent = 0
                for intStart in range(intFrom, len(bytData), 65536):
                    if objShop.intBreaks and intSent >= objShop.intBreakAfter:
                        objShop.intBreaks -= 1
                        self.connection.shutdown(socket.SHUT_RDWR)
                        return
                    bytPiece = bytData[intStart : intStart + 65536]
                    try:
                        self.wfile.write(bytPiece)
                    except OSError:
                        return
                    intSent += len(bytPiece)
                    time.sleep(objShop.dblSlow)

        self.objServer = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.objServer.daemon_threads = True
        threading.Thread(target=self.objServer.serve_forever, daemon=True).start()

    def address(self, strPath: str = "/file.zip") -> str:
        """The address of the file. The app only takes secure ones, so the test turns it into a plain one."""
        return f"https://127.0.0.1:{self.objServer.server_port}{strPath}"
