"""Caddy: a domain of the user's own that leads straight to this computer, with a certificate from Let's Encrypt."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import socket
import ssl
from pathlib import Path

from ..files import write_atomic
from ..layout import LINUX
from ..programs import run_long
from ..tasks import Task
from .kit import Kit, KitError
from .makers import CADDY

PORTS = (80, 443)
_NAME = re.compile(r"(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}")


def clean_name(strName: str) -> str:
    """The name of a website as it is written in settings, or nothing when it cannot be one."""
    strPlain = re.sub(r"^https?://", "", strName.strip().lower()).split("/")[0].rstrip(".")
    with contextlib.suppress(UnicodeError):
        strPlain = strPlain.encode("idna").decode("ascii")
    return strPlain if _NAME.fullmatch(strPlain) else ""


def command(objKit: Kit, strName: str, intPort: int) -> list[str]:
    """What to start so that ``strName`` gets a certificate and leads to ``intPort``."""
    pthData = objKit.data(CADDY)
    # Quotes keep a folder with a space or a brace in its name in one piece.
    strStore = str(pthData / "certificates").replace("\\", "/").replace('"', "")
    strText = f"""# Written by the app at each start. Changes here are lost.
{{
	admin off
	persist_config off
	skip_install_trust
	storage file_system "{strStore}"
	http_port {PORTS[0]}
	https_port {PORTS[1]}
	log default {{
		output stderr
		format json
	}}
}}

{strName} {{
	reverse_proxy 127.0.0.1:{intPort}
}}
"""
    write_atomic(pthData / "Caddyfile", strText.encode())
    return [
        str(objKit.file(CADDY)), "run", "--config", str(pthData / "Caddyfile"), "--adapter", "caddyfile",
    ]  # fmt: skip


def problem_in(strLine: str) -> str:
    """What is wrong, from one line that Caddy wrote, or nothing."""
    try:
        dicLine = json.loads(strLine)
    except ValueError:
        # Mistakes before the start are plain text.
        strLow = strLine.lower()
        if "permission denied" in strLow or "forbidden by its access permissions" in strLow:
            return "This system does not let programs use the ports 80 and 443."
        if "address already in use" in strLow or "only one usage of each socket" in strLow:
            return "Another program uses port 80 or 443, such as IIS, Apache or Skype."
        return ""
    if not isinstance(dicLine, dict) or dicLine.get("msg") != "could not get certificate from issuer":
        return ""
    strWhy = str(dicLine.get("error") or "")
    if re.search(r"NXDOMAIN|no valid A records|:dns\b", strWhy):
        return "The name does not lead to this computer yet. After a change at your domain it can take an hour."
    if re.search(r":connection\b|Timeout|refused|:tls\b|:unauthorized\b", strWhy):
        return "Let's Encrypt could not reach this computer. Forward the ports 80 and 443 to it in your router."
    if "rateLimited" in strWhy:
        return "Let's Encrypt gave too many certificates for this name lately. Wait a day."
    return "Let's Encrypt did not give a certificate for this name."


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


def give_rights(objKit: Kit, objTask: Task) -> None:
    """Lets Caddy, and nothing else, use the two ports. Linux asks for the password."""
    if not needs_rights():
        return
    pthProgram = objKit.file(CADDY)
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
    raise KitError(f"Caddy may not use the ports 80 and 443 yet. Open a terminal and run: sudo {' '.join(lstWords)}")
