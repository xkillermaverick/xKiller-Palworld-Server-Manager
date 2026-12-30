"""What the router says about the address it got, asked from a router that is played here."""

from __future__ import annotations

import contextlib
import socket
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from conftest import spin
from xkpal.core import addresses, routers

KIND = "urn:schemas-upnp-org:service:WANIPConnection:1"
LISTED = f"""<root><URLBase>http://192.0.2.99/</URLBase><service><serviceType>urn:other</serviceType>
<controlURL>/wrong</controlURL></service><service><serviceType>{KIND}</serviceType>
<controlURL>/ctl?a=1&amp;b=2</controlURL></service></root>"""


class _Router(BaseHTTPRequestHandler):
    """Tells its list of services, and its address on the internet."""

    strOutside = "100.72.3.4"

    def log_message(self, *_tupMore: object) -> None:
        """Says nothing."""

    def do_GET(self) -> None:
        """Gives the list, or leads somewhere else."""
        if self.path == "/away":
            self.send_response(302)
            self.send_header("Location", "/list.xml")
            self.end_headers()
            return
        self._answer(LISTED)

    def do_POST(self) -> None:
        """Answers the one question it knows."""
        blnRight = self.path == "/ctl?a=1&b=2" and self.headers["SOAPAction"] == f'"{KIND}#GetExternalIPAddress"'
        strSaid = f"<NewExternalIPAddress>{self.strOutside}</NewExternalIPAddress>" if blnRight else "<fault/>"
        self._answer(strSaid)

    def _answer(self, strText: str) -> None:
        """Sends a text."""
        self.send_response(200)
        self.end_headers()
        self.wfile.write(strText.encode())


@pytest.fixture
def router() -> Iterator[object]:
    """Starts one. Gives a function that sets the place it names, and where it listens."""
    objPages = HTTPServer(("127.0.0.1", 0), _Router)
    threading.Thread(target=objPages.serve_forever, daemon=True).start()
    lstPlace = [f"http://127.0.0.1:{objPages.server_port}/list.xml"]
    sckHear = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sckHear.bind(("127.0.0.1", 0))

    def hear() -> None:
        """Answers whoever asks for a router."""
        with contextlib.suppress(OSError):
            while True:
                bytAsked, tupWho = sckHear.recvfrom(2000)
                assert bytAsked.startswith(b"M-SEARCH * HTTP/1.1\r\n")
                strPlace = lstPlace[0].replace("PORT", str(objPages.server_port))
                sckHear.sendto(f"HTTP/1.1 200 OK\r\nLocation: {strPlace}\r\n\r\n".encode(), tupWho)

    threading.Thread(target=hear, daemon=True).start()
    yield lambda strPlace="": (lstPlace.__setitem__(0, strPlace or lstPlace[0]), sckHear.getsockname())[1]
    sckHear.close()
    objPages.shutdown()


def test_the_router_says_its_address(router) -> None:
    """Its list is read, and the right service is asked."""
    assert routers.outside(router(), 3) == "100.72.3.4"


@pytest.mark.parametrize(
    "strPlace",
    ["http://192.0.2.50/list.xml", "https://127.0.0.1/list.xml", "file:///etc/passwd", "http://127.0.0.1:PORT/away"],
)
def test_only_the_router_itself_is_asked(router, strPlace) -> None:
    """An answer that points to another computer, to a file or on to somewhere else counts as none."""
    assert routers.outside(router(strPlace), 1) == ""


def test_no_router_answers() -> None:
    """It gives up soon and says nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sckQuiet:
        sckQuiet.bind(("127.0.0.1", 0))
        dblStart = time.monotonic()
        assert routers.outside(sckQuiet.getsockname(), 0.3) == ""
        assert time.monotonic() - dblStart < 2


@pytest.mark.parametrize(
    ("strRouter", "enmWhy"),
    [
        ("", routers.Why.NOTHING),
        ("203.0.113.9", routers.Why.NOTHING),
        ("198.51.100.7", routers.Why.NOTHING),
        ("100.72.3.4", routers.Why.SHARED),
        ("192.168.178.20", routers.Why.BEHIND),
        ("0.0.0.0", routers.Why.NOTHING),
    ],
)
def test_what_the_address_means(strRouter, enmWhy) -> None:
    """The range for shared addresses, a second router, and everything that is in order."""
    assert routers.why(strRouter) is enmWhy


def test_the_server_page_says_it(bench, window, monkeypatch) -> None:
    """Looking up the address tells that nobody can reach it, and it goes away when that is over."""
    lstOutside = ["100.72.3.4"]
    monkeypatch.setattr(addresses, "internet", lambda: "203.0.113.9")
    monkeypatch.setattr(routers, "outside", lambda: lstOutside[0])
    window.open("server")
    wgtServer = window.page
    assert wgtServer.wgtShared.isHidden()

    def look(fncReady) -> None:
        """Presses the button and waits for the answer."""
        wgtServer.btnAway.click()
        spin(fncReady)

    look(lambda: not wgtServer.wgtShared.isHidden())
    assert "shares" in wgtServer.wgtShared.lblHelp.text()
    lstOutside[0] = "192.168.178.20"
    look(lambda: "second router" in wgtServer.wgtShared.lblHelp.text())
    lstOutside[0] = ""
    look(wgtServer.wgtShared.isHidden)
