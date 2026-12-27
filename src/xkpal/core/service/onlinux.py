"""The service on Linux: a unit of systemd that belongs to this user, so it never needs the rights of root."""

from __future__ import annotations

import getpass
import os
import time
from pathlib import Path

from ..ways.base import WayError, ask, last_line
from .plan import Plan, ServiceError, is_linux_without_systemd

_PLACE = Path("~/.config/systemd/user")
# systemd keeps a file with the name of each user whose programs may stay.
_STAYING = Path("/var/lib/systemd/linger")
_PATIENCE = 15.0


def _quoted(strWord: str, blnCommand: bool = True) -> str:
    """A word in the way systemd reads it. A dollar sign only means something in commands."""
    strWord = strWord.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return f'"{strWord.replace("$", "$$") if blnCommand else strWord}"'


def unit(objPlan: Plan) -> str:
    """The file that describes the service."""
    lstLines = [
        "[Unit]",
        f"Description={objPlan.strTitle.replace('%', '%%')}",
        "StartLimitIntervalSec=0",
        "# When the app is uninstalled, nothing keeps trying to start it.",
        f"ConditionPathExists={objPlan.lstCommand[0].replace('%', '%%')}",
        "",
        "[Service]",
        f"ExecStart={' '.join(map(_quoted, objPlan.lstCommand))}",
        *(f"Environment={_quoted(f'{strName}={strValue}', False)}" for strName, strValue in objPlan.dicEnvironment.items()),
        "Restart=always",
        "RestartSec=5",
        "# The game server goes on while the app is updated or started again.",
        "KillMode=process",
        "TimeoutStopSec=150",
        *(["NoNewPrivileges=yes"] if objPlan.blnStrict else []),
        "",
        "[Install]",
        "WantedBy=default.target",
    ]
    return "\n".join(lstLines) + "\n"


class UserUnits:
    """Services of this user. They run without anybody signed in as soon as Linux is told to let this user stay."""

    def problem(self) -> str:
        """Why this computer cannot do it, or nothing."""
        if is_linux_without_systemd():
            return "This Linux does not use systemd. Let your own start-up system run the app with --no-window instead."
        return ""

    def _file(self, strName: str) -> Path:
        """Where the unit is."""
        return _PLACE.expanduser() / f"{strName}.service"

    def _systemctl(self, *tupWords: str) -> tuple[int, str]:
        """Asks the part of systemd that belongs to this user. Over SSH or with sudo, the way to it is not always set."""
        strRuntime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"  # type: ignore[attr-defined]
        try:
            return ask(["systemctl", "--user", *tupWords], dblLimit=200, dicMore={"XDG_RUNTIME_DIR": strRuntime})
        except WayError as excError:
            raise ServiceError(str(excError)) from excError

    def there(self, strName: str) -> bool:
        """Says if the service is set up."""
        return self._file(strName).is_file()

    def runs(self, strName: str) -> bool:
        """Says if the service runs now."""
        return not self.problem() and self._systemctl("is-active", f"{strName}.service")[0] == 0

    def turn_on(self, objPlan: Plan, pthNotes: Path) -> None:
        """Puts it in place and starts it."""
        self._let_stay()
        strUnit, pthUnit = f"{objPlan.strName}.service", self._file(objPlan.strName)
        pthUnit.parent.mkdir(parents=True, exist_ok=True)
        pthUnit.write_text(unit(objPlan), encoding="utf-8")
        for tupWords in (("daemon-reload",), ("enable", strUnit), ("restart", strUnit)):
            intCode, strOutput = self._systemctl(*tupWords)
            if intCode:
                pthUnit.unlink(missing_ok=True)
                raise ServiceError(f"Linux did not accept the service: {last_line(strOutput)}")

    def _let_stay(self) -> None:
        """Lets the programs of this user run while nobody is signed in."""
        strUser = getpass.getuser()
        if (_STAYING / strUser).exists():
            return
        try:
            intCode, strOutput = ask(["loginctl", "enable-linger", strUser], dblLimit=60)
        except WayError as excError:
            raise ServiceError(str(excError)) from excError
        if intCode:
            raise ServiceError(
                f"Linux did not let your programs run without you: {last_line(strOutput)}. "
                f"Run this once in a terminal, then try again: sudo loginctl enable-linger {strUser}"
            )
        # The first time, Linux needs a moment to get ready.
        dblEnd = time.monotonic() + _PATIENCE
        while self._systemctl("show-environment")[0] and time.monotonic() < dblEnd:
            time.sleep(0.5)

    def turn_off(self, objPlan: Plan, pthNotes: Path) -> None:
        """Stops it and removes it. Other services of this user may need to stay, so that permission is left alone."""
        strUnit = f"{objPlan.strName}.service"
        intCode, strOutput = self._systemctl("disable", "--now", strUnit)
        if intCode and self.runs(objPlan.strName):
            raise ServiceError(f"Linux did not stop the service: {last_line(strOutput)}")
        self._file(objPlan.strName).unlink(missing_ok=True)
        self._systemctl("daemon-reload")
        self._systemctl("reset-failed", strUnit)
