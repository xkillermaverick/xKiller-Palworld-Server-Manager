"""A domain of the user's own that leads straight to this computer, through the web server the user chose."""

from __future__ import annotations

import contextlib
import errno
import os
import re
import shlex
import shutil
import socket
import ssl
from collections.abc import Mapping
from pathlib import Path

from ..files import write_atomic
from ..layout import LINUX, MAC, WINDOWS
from ..programs import run_long
from ..tasks import Task
from . import letsencrypt
from .kit import Kit, KitError
from .makers import APACHE, CADDY, NGINX, Program

PORTS = (80, 443)
# The web servers people can choose from. Caddy needs the least, so it is the first one.
SERVERS = (CADDY, NGINX, APACHE)
# The ones whose certificate the app looks after.
HELPED = (NGINX, APACHE)
_NAME = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}")


def clean_name(strName: str) -> str:
    """The name of a website as it is written in settings, or nothing when it cannot be one."""
    strPlain = re.sub(r"^https?://", "", strName.strip().lower()).split("/")[0].rstrip(".")
    with contextlib.suppress(UnicodeError):
        strPlain = strPlain.encode("idna").decode("ascii")
    return strPlain if _NAME.fullmatch(strPlain) else ""


def command(objKit: Kit, objProgram: Program, dicNames: Mapping[str, int]) -> list[str]:
    """What to start so that each name leads to its port, with a certificate. The first name is the main one."""
    pthData = objKit.data(objProgram)
    pthProgram = objKit.file(objProgram)
    if objProgram is CADDY:
        pthSettings = pthData / "Caddyfile"
        write_atomic(pthSettings, _for_caddy(pthData, dicNames).encode())
        return [str(pthProgram), "run", "--config", str(pthSettings), "--adapter", "caddyfile"]
    # These two do not get certificates by themselves, and do not start without one.
    for strName in dicNames:
        letsencrypt.stand_in(pthData / "certificates", strName)
    (pthData / "proof").mkdir(exist_ok=True)
    (pthData / "temp").mkdir(exist_ok=True)
    pthSettings = pthData / f"{objProgram.strId}.conf"
    if objProgram is NGINX:
        write_atomic(pthSettings, _for_nginx(pthData, dicNames).encode())
        # What goes wrong before it has read its settings goes to the same place as the rest.
        return [str(pthProgram), "-p", str(pthData), "-c", str(pthSettings), "-e", "stderr"]
    (pthData / "mime.types").touch()
    write_atomic(pthSettings, _for_apache(pthData, pthProgram, dicNames).encode())
    lstStay = [] if WINDOWS else ["-D", "FOREGROUND"]
    return [str(pthProgram), "-f", str(pthSettings), *lstStay]


def quoted(pthOne: Path) -> str:
    """A place as it is written in settings. Quotes keep one with a space in its name in one piece."""
    strPlace = str(pthOne).replace("\\", "/")
    if re.search(r'["$\r\n{}]', strPlace):
        raise KitError("The app's folder has a sign in its name that web servers do not understand.")
    return f'"{strPlace}"'


FIRST = "# Written by the app at each start. Changes here are lost.\n"


def _udp_taken(intPort: int) -> bool:
    """Whether another program has this port for UDP. Web pages come over TCP, so it is easily missed."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sckTry:
        try:
            sckTry.bind(("", intPort))
        except OSError as excWhy:
            # Windows also says "not allowed" for it. Elsewhere that only means that the app is no administrator.
            return excWhy.errno == errno.EADDRINUSE or (WINDOWS and isinstance(excWhy, PermissionError))
    return False


def _for_caddy(pthData: Path, dicNames: Mapping[str, int]) -> str:
    """The settings of Caddy."""
    strPlaces = "\n".join(
        f"{strName} {{\n\treverse_proxy 127.0.0.1:{intPort}\n}}\n" for strName, intPort in dicNames.items()
    )
    # HTTP/3 needs the port for UDP too. Without it, Caddy would not start at all, and browsers go on with HTTP/2.
    strSpeed = "\tservers {\n\t\tprotocols h1 h2\n\t}\n" if _udp_taken(PORTS[1]) else ""
    return f"""{FIRST}{{
\tadmin off
\tpersist_config off
\tskip_install_trust
\tstorage file_system {quoted(pthData / "certificates")}
\thttp_port {PORTS[0]}
\thttps_port {PORTS[1]}
\tlog default {{
\t\toutput stderr
\t\tformat json
\t}}
{strSpeed}}}

{strPlaces}"""


def _place_for_nginx(pthData: Path, strName: str, intPort: int, *, blnMain: bool) -> str:
    """One name in the settings of nginx: to the encrypted address, and from there to the port."""
    pthChain, pthKey = letsencrypt.files(pthData / "certificates", strName)
    return f"""
    server {{
        listen {PORTS[0]}{" default_server" if blnMain else ""};
        server_name {strName};
        location /{letsencrypt.PROOF}/ {{ root {quoted(pthData / "proof")}; default_type text/plain; }}
        location / {{ return 301 https://{strName}$request_uri; }}
    }}
    server {{
        listen {PORTS[1]} ssl;
        server_name {strName};
        ssl_certificate {quoted(pthChain)};
        ssl_certificate_key {quoted(pthKey)};
        location / {{
            proxy_pass http://127.0.0.1:{intPort};
            proxy_http_version 1.1;
            proxy_set_header Host $host;
            proxy_set_header Connection "";
            proxy_set_header X-Forwarded-For $remote_addr;
            proxy_set_header X-Forwarded-Proto https;
            proxy_buffering off;
            proxy_request_buffering off;
            proxy_read_timeout 1h;
        }}
    }}"""


def _for_nginx(pthData: Path, dicNames: Mapping[str, int]) -> str:
    """The settings of nginx. A name nobody chose gets no answer."""
    strPlaces = "".join(
        _place_for_nginx(pthData, strName, intPort, blnMain=not intAt)
        for intAt, (strName, intPort) in enumerate(dicNames.items())
    )
    strTemps = "\n".join(
        f"    {strKind}_temp_path {quoted(pthData / 'temp' / strKind)};"
        for strKind in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi")
    )
    return f"""{FIRST}daemon off;
worker_processes 1;
pid {quoted(pthData / "nginx.pid")};
error_log stderr warn;
events {{ worker_connections 1024; }}
http {{
    access_log off;
    server_tokens off;
    client_max_body_size 0;
{strTemps}
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:door:2m;
    server {{
        listen {PORTS[1]} ssl default_server;
        ssl_reject_handshake on;
    }}{strPlaces}
}}
"""


# What Apache needs for this, in the order it wants. Some systems have a part of it built in already.
_WORK = ("mpm_event", "mpm_worker", "mpm_prefork")  # Ways to handle many visitors. The first one that is there is used.
_PARTS = (
    "unixd", "authn_core", "authz_core", "mime", "log_config", "alias", "headers", "socache_shmcb", "ssl",
    "proxy", "proxy_http",
)  # fmt: skip
_PART_PLACES = (
    "/usr/lib/apache2/modules", "/usr/lib64/httpd/modules", "/etc/httpd/modules", "/usr/lib/httpd/modules",
    "/usr/lib64/apache2", "/usr/lib/apache2", "/opt/homebrew/lib/httpd/modules", "/usr/local/lib/httpd/modules",
)  # fmt: skip


def apache_parts(pthProgram: Path, tupParts: tuple[str, ...]) -> str:
    """The lines that load parts of Apache. One that is not there is built in, or this Apache does not have it."""
    pthParts = pthProgram.parents[1] / "modules"
    if not WINDOWS:
        tupPlaces = _PART_PLACES
        # A Mac brings its own Apache, and the parts of the one from Homebrew do not fit it. That one names its folder.
        if MAC and not any(bytOne in pthProgram.read_bytes() for bytOne in (b"/opt/homebrew/", b"/usr/local/")):
            tupPlaces = ("/usr/libexec/apache2",)
        pthParts = next((Path(strOne) for strOne in tupPlaces if Path(strOne, "mod_ssl.so").is_file()), pthParts)
    lstWork = [strPart for strPart in _WORK if (pthParts / f"mod_{strPart}.so").is_file()]
    return "\n".join(
        f"LoadModule {strPart}_module {quoted(pthParts / f'mod_{strPart}.so')}"
        for strPart in (*lstWork[:1], *tupParts)
        if (pthParts / f"mod_{strPart}.so").is_file()
    )


def _place_for_apache(pthData: Path, strName: str, intPort: int) -> str:
    """One name in the settings of Apache: to the encrypted address, and from there to the port."""
    pthChain, pthKey = letsencrypt.files(pthData / "certificates", strName)
    return rf"""<VirtualHost *:{PORTS[0]}>
    ServerName {strName}
    Alias /{letsencrypt.PROOF}/ {quoted(pthData / "proof" / letsencrypt.PROOF)[:-1]}/"
    RedirectMatch 301 "^/(?!\.well-known/acme-challenge/)(.*)$" "https://{strName}/$1"
</VirtualHost>
<VirtualHost *:{PORTS[1]}>
    ServerName {strName}
    SSLEngine on
    SSLCertificateFile {quoted(pthChain)}
    SSLCertificateKeyFile {quoted(pthKey)}
    ProxyPreserveHost On
    ProxyRequests Off
    ProxyTimeout 3600
    RequestHeader unset X-Forwarded-For
    RequestHeader set X-Forwarded-Proto https
    ProxyPass / http://127.0.0.1:{intPort}/ flushpackets=on
    ProxyPassReverse / http://127.0.0.1:{intPort}/
</VirtualHost>
"""


def _for_apache(pthData: Path, pthProgram: Path, dicNames: Mapping[str, int]) -> str:
    """The settings of Apache, with only the parts it needs."""
    strPlaces = "".join(_place_for_apache(pthData, strName, intPort) for strName, intPort in dicNames.items())
    # Two lines for the errors: the ones before the settings are read, and the ones after.
    strErrors = quoted(pthData / "errors.log")
    return rf"""{FIRST}ServerRoot {quoted(pthProgram.parents[1] if WINDOWS else pthData)}
{apache_parts(pthProgram, _PARTS)}
DefaultRuntimeDir {quoted(pthData / "temp")}
PidFile {quoted(pthData / "apache.pid")}
TypesConfig {quoted(pthData / "mime.types")}
ServerName {next(iter(dicNames))}
ServerTokens Prod
ServerSignature Off
TraceEnable Off
Timeout 60
LogLevel warn
ErrorLog {strErrors if WINDOWS else '"/dev/stderr"'}
Listen {PORTS[0]}
Listen {PORTS[1]}
SSLProtocol -all +TLSv1.2 +TLSv1.3
SSLSessionCache "shmcb:{str(pthData / "temp" / "sessions").replace(chr(92), "/")}(512000)"
<Directory />
    AllowOverride None
    Require all denied
</Directory>
<Directory {quoted(pthData / "proof")}>
    Require all granted
</Directory>
{strPlaces}"""


def last_words(objKit: Kit, objProgram: Program) -> list[str]:
    """What a web server wrote down before it ended. Apache on Windows has no other way to say it."""
    try:
        bytAll = (objKit.data(objProgram) / "errors.log").read_bytes()
    except OSError:
        return []
    return bytAll[-8192:].decode("utf-8", "replace").splitlines()[-10:]


def proved(strName: str, intPort: int = PORTS[1]) -> bool:
    """Says if this computer now answers under the name with a certificate that browsers trust."""
    try:
        with (
            socket.create_connection(("127.0.0.1", intPort), 3) as sckPlain,
            ssl.create_default_context().wrap_socket(sckPlain, server_hostname=strName),
        ):
            return True
    except OSError:
        return False


def needs_rights() -> bool:
    """Says if this Linux keeps the ports below 1024 to itself."""
    if not LINUX or not os.geteuid():
        return False
    try:
        return int(Path("/proc/sys/net/ipv4/ip_unprivileged_port_start").read_text(encoding="ascii")) > PORTS[0]
    except (OSError, ValueError):
        return True


def give_rights(objKit: Kit, objProgram: Program, objTask: Task) -> None:
    """Lets this web server, and nothing else, use the two ports. Linux asks for the password."""
    if not needs_rights():
        return
    pthProgram = objKit.file(objProgram)
    strTool = shutil.which("setcap", path=f"{os.environ.get('PATH', '')}:/usr/sbin:/sbin") or "/usr/sbin/setcap"
    strGet = shutil.which("getcap", path=f"{os.environ.get('PATH', '')}:/usr/sbin:/sbin")
    if strGet and "cap_net_bind_service" in run_long([strGet, str(pthProgram)], objTask, dblLimit=15)[1]:
        return
    lstWords = [strTool, "cap_net_bind_service=+ep", str(pthProgram)]
    strAsk = shutil.which("pkexec")
    if strAsk and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        objTask.update("Asking for the ports 80 and 443")
        if not run_long([strAsk, *lstWords], objTask, dblLimit=300)[0]:
            return
    raise KitError(
        f"{objProgram.strName} may not use the ports 80 and 443 yet. Open a terminal and run: sudo {shlex.join(lstWords)}"
    )
