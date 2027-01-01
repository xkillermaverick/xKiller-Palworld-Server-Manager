"""The web servers people can choose from, each one for real, with a certificate office on this computer."""

from __future__ import annotations

import datetime
import ipaddress
import json
import os
import platform
import socket
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from conftest import free_port
from xkpal.core.hosting import backends, front, letsencrypt, makers, renewal, words
from xkpal.core.hosting.door import DIRECT, Door
from xkpal.core.hosting.kit import Kit, KitError
from xkpal.core.hosting.makers import CADDY
from xkpal.core.tasks import Task

NAME = "play.example.com"
PEBBLE = "https://github.com/letsencrypt/pebble/releases/download/v2.10.3"
fncReal = pytest.mark.skipif(
    not os.environ.get("GITHUB_ACTIONS") and not os.environ.get("PEBBLE"), reason="needs the real programs"
)


class _Site(BaseHTTPRequestHandler):
    """Plays the website behind the web server, and tells what it was asked."""

    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        """Answers with the headers that came."""
        bytBody = json.dumps({"path": self.path, **{strOne.lower(): strTwo for strOne, strTwo in self.headers.items()}})
        self.send_response(200)
        self.send_header("Content-Length", str(len(bytBody)))
        self.end_headers()
        self.wfile.write(bytBody.encode())

    def log_message(self, *_tupMore: object) -> None:
        """Says nothing."""


@pytest.fixture
def website():
    """A website on this computer. Gives its port."""
    objSite = ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=objSite.serve_forever, daemon=True).start()
    yield objSite.server_port
    objSite.shutdown()


@pytest.fixture(scope="session")
def tools(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The test office that Let's Encrypt publishes, and its own name server."""
    if strHave := os.environ.get("PEBBLE"):
        return Path(strHave)
    pthTools = tmp_path_factory.mktemp("pebble")
    strSystem = {"win32": "windows", "darwin": "darwin"}.get(sys.platform, "linux")
    strChip = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "amd64"
    for strName in ("pebble", "pebble-challtestsrv"):
        pthPacked = pthTools / f"{strName}.tar.gz"
        urllib.request.urlretrieve(f"{PEBBLE}/{strName}-{strSystem}-{strChip}.tar.gz", pthPacked)
        with tarfile.open(pthPacked) as filTar:
            filTar.extractall(pthTools / "packed", filter="data")
    for pthOne in (pthTools / "packed").rglob("pebble*"):
        if pthOne.is_file():
            pthOne.rename(pthTools / pthOne.name).chmod(0o755)
    return pthTools


@pytest.fixture
def office(tools: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Runs it. Every name leads to this computer there, and the app asks it instead of Let's Encrypt."""
    lstPorts = [free_port() for _intOne in range(6)]
    intOffice, intManage, intWeb, intSecure, intNames, intTalk = lstPorts
    monkeypatch.setattr(front, "PORTS", (intWeb, intSecure))
    pthHere = tmp_path / "office"
    pthHere.mkdir()
    bytCertificate = _own_certificate(pthHere)
    (pthHere / "pebble.json").write_text(
        json.dumps(
            {
                "pebble": {
                    "listenAddress": f"127.0.0.1:{intOffice}",
                    "managementListenAddress": f"127.0.0.1:{intManage}",
                    "certificate": "office.pem",
                    "privateKey": "office.key",
                    "httpPort": intWeb,
                    "tlsPort": intSecure,
                    "ocspResponderURL": "",
                    "externalAccountBindingRequired": False,
                }
            }
        )
    )
    strEnding = ".exe" if sys.platform == "win32" else ""
    lstNames = [str(tools / f"pebble-challtestsrv{strEnding}"), "-defaultIPv4", "127.0.0.1", "-defaultIPv6", ""]
    lstNames += ["-dnsserver", f"127.0.0.1:{intNames}", "-http01", "", "-https01", "", "-tlsalpn01", "", "-doh", ""]
    lstNames += ["-management", f"127.0.0.1:{intTalk}"]
    lstOffice = [str(tools / f"pebble{strEnding}"), "-config", "pebble.json", "-dnsserver", f"127.0.0.1:{intNames}"]
    filSaid = (pthHere / "said.txt").open("w")
    lstRunning = [
        subprocess.Popen(
            lstOne, cwd=pthHere, stdout=filSaid, stderr=subprocess.STDOUT, env=os.environ | {"PEBBLE_VA_NOSLEEP": "1"}
        )
        for lstOne in (lstNames, lstOffice)
    ]
    objTrust = ssl.create_default_context(cadata=bytCertificate.decode())
    strRoot = _ask_until(f"https://127.0.0.1:{intManage}/roots/0", objTrust)

    # From now on this computer trusts the test office, like browsers trust the real one.
    fncBefore = ssl.create_default_context
    monkeypatch.setattr(ssl, "create_default_context", lambda *_tupMore, **_dicMore: fncBefore(cadata=strRoot))
    monkeypatch.setitem(letsencrypt.obtain.__kwdefaults__, "strOffice", f"https://127.0.0.1:{intOffice}/dir")
    monkeypatch.setitem(letsencrypt.obtain.__kwdefaults__, "objTrust", objTrust)
    monkeypatch.setattr(front.proved, "__defaults__", (intSecure,))
    # Caddy asks by itself, so it has to be told where.
    fncCaddy, strCertificate = front._for_caddy, (pthHere / "office.pem").as_posix()
    strMore = f'admin off\n\tacme_ca https://127.0.0.1:{intOffice}/dir\n\tacme_ca_root "{strCertificate}"\n'
    monkeypatch.setattr(front, "_for_caddy", lambda *tupMore: fncCaddy(*tupMore).replace("admin off\n", strMore))
    yield intSecure
    for prcOne in lstRunning:
        prcOne.kill()
        prcOne.wait(10)
    filSaid.close()


def _own_certificate(pthHere: Path) -> bytes:
    """The certificate of the office itself. The newest Python may have to wait for this package."""
    pytest.importorskip("cryptography")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    objKey, dtmNow = ec.generate_private_key(ec.SECP256R1()), datetime.datetime.now(datetime.UTC)
    objWho = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "the office")])
    objNew = (
        x509.CertificateBuilder()
        .subject_name(objWho)
        .issuer_name(objWho)
        .public_key(objKey.public_key())
        .serial_number(7)
        .not_valid_before(dtmNow - datetime.timedelta(days=1))
        .not_valid_after(dtmNow + datetime.timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(objKey, hashes.SHA256())
    )
    bytKey = objKey.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    (pthHere / "office.key").write_bytes(bytKey)
    bytNew = objNew.public_bytes(serialization.Encoding.PEM)
    (pthHere / "office.pem").write_bytes(bytNew)
    return bytNew


def _ask_until(strUrl: str, objTrust: ssl.SSLContext) -> str:
    """Asks until somebody answers."""
    dblEnd = time.monotonic() + 30
    while True:
        try:
            with urllib.request.urlopen(strUrl, timeout=5, context=objTrust) as objAnswer:
                return objAnswer.read().decode()
        except OSError:
            if time.monotonic() > dblEnd:
                raise
            time.sleep(0.2)


def _visit(intPort: int, strPath: str, strName: str = NAME, *, blnPlain: bool = False) -> str:
    """Opens one page like a visitor whose name server says that the name is this computer."""
    with socket.create_connection(("127.0.0.1", intPort), 15) as sckPlain:
        sckTalk = sckPlain if blnPlain else ssl.create_default_context().wrap_socket(sckPlain, server_hostname=strName)
        sckTalk.sendall(
            f"GET {strPath} HTTP/1.1\r\nHost: {strName}\r\nX-Forwarded-For: 6.6.6.6\r\nConnection: close\r\n\r\n".encode()
        )
        bytAll = b""
        while bytPart := sckTalk.recv(65536):
            bytAll += bytPart
        return bytAll.decode()


def _here(objProgram: makers.Program) -> bool:
    """Says if a web server can be used on this computer without a password."""
    return (
        sys.platform == "win32"
        or bool(os.environ.get("GITHUB_ACTIONS"))
        or objProgram is CADDY
        or objProgram.in_system() is not None
    )


@fncReal
@pytest.mark.parametrize("objProgram", front.SERVERS, ids=lambda objOne: objOne.strId)
def test_a_real_web_server(objProgram, office: int, website: int, tmp_path: Path) -> None:
    """It is installed, gets a real certificate, renews it, and leads visitors to the website."""
    if not _here(objProgram):
        pytest.skip(f"{objProgram.strName} is not on this computer.")
    # A space in the name, because many people have one in theirs.
    objKit = Kit(tmp_path / "my web")
    strVersion = objKit.install(objProgram, Task("Trying"))
    print(objProgram.strName, strVersion)
    objDoor = Door(objKit, lambda: None)
    pthData = objKit.data(objProgram)

    def open_up() -> None:
        """Looks after it like the app does, until visitors get through."""
        dblEnd = time.monotonic() + 90
        while not objDoor.address:
            objDoor.tick()
            time.sleep(0.1)
            if time.monotonic() > dblEnd:
                # Printed, because a long message of a test is cut.
                print("\n".join([*objDoor._objHelper.objLast, str(front.last_words(objKit, objProgram))]))
                pytest.fail(objDoor.strProblem)

    try:
        objDoor.start(DIRECT, NAME, website, objProgram.strId)
        open_up()
        strSaid = _visit(office, "/one/two?three=4%2F5")
        assert "200" in strSaid.splitlines()[0]
        dicSaid = json.loads(strSaid[strSaid.index("{") : strSaid.rindex("}") + 1])
        assert dicSaid["path"] == "/one/two?three=4%2F5"
        assert dicSaid["host"].split(":")[0] == NAME
        assert dicSaid["x-forwarded-proto"] == "https"
        assert dicSaid["x-forwarded-for"] == "127.0.0.1", "nobody can say that he is somebody else"
        strPlain = _visit(front.PORTS[0], "/one?two=3", blnPlain=True)
        assert strPlain.splitlines()[0].split()[1] in ("301", "308")
        assert f"Location: https://{NAME}/one?two=3" in strPlain
        if objProgram is CADDY:
            return
        assert "404" in _visit(front.PORTS[0], "/.well-known/acme-challenge/nothing", blnPlain=True).splitlines()[0]
        assert not [pthOne for pthOne in (pthData / "proof").rglob("*") if pthOne.is_file()], "the proof is gone afterwards"
        # The next one, as if two thirds of the time were over.
        pthChain = letsencrypt.files(pthData / "certificates", NAME)[0]
        bytFirst = pthChain.read_bytes()
        assert not letsencrypt.due(pthData / "certificates", NAME)
        letsencrypt.obtain(pthData / "certificates", NAME, pthData / "proof", Task("Renewing"))
        assert pthChain.read_bytes() != bytFirst
        objDoor._new_certificate()
        assert not objDoor.address
        open_up()
        assert "200" in _visit(office, "/").splitlines()[0]
    finally:
        objDoor.stop()
        objKit.remove(objProgram)
    assert not objKit.version(objProgram), "nothing holds the files any more"


def test_caddy_starts_when_something_else_has_the_port_for_udp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """HTTP/3 comes over UDP. When another program sits there, Caddy goes on without it."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sckOther:
        sckOther.bind(("", 0))
        monkeypatch.setattr(front, "PORTS", (80, sckOther.getsockname()[1]))
        assert "protocols h1 h2\n" in front._for_caddy(tmp_path, {NAME: 8080})
    assert "protocols" not in front._for_caddy(tmp_path, {NAME: 8080})


def test_what_web_servers_say() -> None:
    """Their words become ones that help."""
    strLine = '{"level":"error","msg":"could not get certificate from issuer","error":"%s"}'
    assert "does not lead to this computer" in words.problem_in(strLine % "urn:ietf:params:acme:error:dns - NXDOMAIN")
    assert "router" in words.problem_in(strLine % "urn:ietf:params:acme:error:connection - Timeout during connect")
    for strTaken in (
        "Error: listen tcp :443: bind: address already in use",
        "nginx: [emerg] bind() to 0.0.0.0:80 failed (98: Address already in use)",
        "nginx: [emerg] bind() to 0.0.0.0:80 failed (10048: Only one usage of each socket address)",
        "(OS 10048)Only one usage of each socket address: AH00072: make_sock: could not bind to address 0.0.0.0:80",
        "nginx: [emerg] bind() to 0.0.0.0:80 failed (10013: An attempt was made to access a socket in a way forbidden)",
    ):
        assert words.problem_in(strTaken) == words.TAKEN, strTaken
    for strRights in (
        "Error: listen tcp :80: bind: permission denied",
        "nginx: [emerg] bind() to 0.0.0.0:80 failed (13: Permission denied)",
        "(13)Permission denied: AH00072: make_sock: could not bind to address 0.0.0.0:80",
    ):
        assert words.problem_in(strRights) == words.RIGHTS, strRights
    assert words.problem_in('{"level":"info","msg":"serving initial configuration"}') == ""
    assert words.problem_in("[notice] resuming normal operations") == ""


def test_no_certificate_waits_longer_each_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Let's Encrypt counts the tries that fail, so the app does not try all the time."""
    pytest.importorskip("cryptography")
    lstTries: list[str] = []

    def refuse(_pthFolder: Path, strName: str, *_tupMore: object, **_dicMore: object) -> None:
        """Plays the office on a bad day."""
        lstTries.append(strName)
        raise letsencrypt.NoCertificate("Not today.")

    monkeypatch.setattr(letsencrypt, "obtain", refuse)
    monkeypatch.setattr(renewal.Renewal, "_listens", lambda *_tupMore: True)
    monkeypatch.setattr(renewal, "_PAUSES", (0.05, 600.0))
    lstSaid: list[str] = []
    objRenewal = renewal.Renewal(lambda: lstSaid.append("new"), lstSaid.append)
    objRenewal.start()
    dblEnd = time.monotonic() + 1.5
    while time.monotonic() < dblEnd:
        objRenewal.look(tmp_path, [NAME])
        time.sleep(0.01)
    assert lstTries == [NAME, NAME]
    assert lstSaid == ["Not today.", "Not today."]


def test_one_that_no_browser_trusts_is_replaced(tmp_path: Path) -> None:
    """A web server starts with a stand-in, which counts as missing and is only for the owner to read."""
    pytest.importorskip("cryptography")
    letsencrypt.stand_in(tmp_path, NAME)
    pthChain, pthKey = letsencrypt.files(tmp_path, NAME)
    bytFirst = pthChain.read_bytes()
    assert letsencrypt.due(tmp_path, NAME)
    letsencrypt.stand_in(tmp_path, NAME)
    assert pthChain.read_bytes() == bytFirst
    if sys.platform != "win32":
        assert pthKey.stat().st_mode & 0o077 == 0
    # Only one of the two was written before the power went away.
    pthKey.write_bytes(b"half a file")
    assert letsencrypt.due(tmp_path, NAME)
    letsencrypt.stand_in(tmp_path, NAME)
    assert pthChain.read_bytes() != bytFirst


def test_where_apache_for_windows_comes_from(monkeypatch: pytest.MonkeyPatch) -> None:
    """The newest one is found on the page, and without its checksum it is not used."""
    strFile = "/download/VS18/binaries/httpd-2.4.72-261209-Win64-VS18.zip"
    dicPages = {
        "/download/": f'<a href="{strFile.replace("Win64", "Win32")}">x</a> <a href="{strFile}">y</a>',
        f"{strFile}.txt": f"SHA1-Checksum for: x\nABC\nSHA256-Checksum for: httpd.zip:\n{'AB' * 32}\nSHA512\n",
    }

    def fetch(strUrl: str, **_dicMore: object) -> bytes:
        """Stands in for the website."""
        return dicPages[strUrl.removeprefix("https://www.apachelounge.com")].encode()

    monkeypatch.setattr(makers, "fetch_bytes", fetch)
    objRelease = makers._from_apache_lounge()
    assert objRelease is not None
    assert (objRelease.strVersion, objRelease.strSha256) == ("2.4.72", "ab" * 32)
    dicPages[f"{strFile}.txt"] = "gone"
    assert makers._from_apache_lounge() is None


@pytest.mark.parametrize("strBad", ('a"b', "a$b", "a{b"))
def test_a_folder_with_a_sign_that_means_something(tmp_path: Path, strBad: str) -> None:
    """Settings are text, so a folder cannot add lines of its own to them."""
    with pytest.raises(front.KitError):
        front._for_nginx(tmp_path / strBad, {NAME: 1234})


@pytest.mark.skipif(sys.platform == "win32", reason="On Windows the app brings its own MariaDB.")
def test_mysql_is_never_replaced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """MySQL answers to a name that MariaDB has too. It is not taken for it, and nothing is installed over it."""
    pthPlace = tmp_path / "bin"
    pthPlace.mkdir()
    pthServer = pthPlace / "mysqld"
    pthServer.write_text('#!/bin/sh\necho "mysqld  Ver 8.4.7-0ubuntu0.24.04.1 for Linux on x86_64 ((Ubuntu))"\n')
    pthServer.chmod(0o755)
    monkeypatch.setattr(makers.shutil, "which", lambda strName, **_dicMore: str(pthServer) if strName == "mysqld" else None)
    assert backends.MARIADB.in_system() is None
    assert backends.MARIADB.rival() == "MySQL"
    with pytest.raises(KitError, match="MySQL is on this computer"):
        Kit(tmp_path / "kit").install(backends.MARIADB, Task("Trying"))
    # The same name, but this time it is MariaDB.
    pthServer.write_text(
        '#!/bin/sh\necho "mysqld  Ver 11.8.3-MariaDB-0+deb13u1 from Debian for debian-linux-gnu on x86_64"\n'
    )
    os.utime(pthServer, (time.time() + 5,) * 2)
    assert backends.MARIADB.in_system() == pthServer.resolve()
    assert not backends.MARIADB.rival()
