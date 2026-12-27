"""The service on a Mac: a job of launchd that starts with the computer and runs as the user who set it up."""

from __future__ import annotations

import getpass
import plistlib
import shlex
from pathlib import Path

from ..ways.base import WayError, ask, last_line
from .plan import Plan, ServiceError

_PLACE = Path("/Library/LaunchDaemons")
_PREFIX = "com.xkillerclan."
# launchd only knows the first four of these. Homebrew and Docker put their programs in the others.
_PROGRAMS = "/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/opt/homebrew/bin"


def job(objPlan: Plan) -> bytes:
    """The file that describes the service."""
    return plistlib.dumps(
        {
            "Label": _PREFIX + objPlan.strName,
            "ProgramArguments": objPlan.lstCommand,
            "EnvironmentVariables": {"PATH": _PROGRAMS, "HOME": str(Path.home()), **objPlan.dicEnvironment},
            "UserName": getpass.getuser(),
            "RunAtLoad": True,
            # Not when the app was thrown away.
            "KeepAlive": {"PathState": {objPlan.lstCommand[0]: True}},
            "ThrottleInterval": 10,
            "ExitTimeOut": 150,
            # The game server goes on while the app is updated or started again.
            "AbandonProcessGroup": True,
        }
    )


class MacDaemons:
    """Services that start with the computer. A Mac asks for the password when one is added or removed."""

    def problem(self) -> str:
        """Every Mac has launchd."""
        return ""

    def _file(self, strName: str) -> Path:
        """Where the description is."""
        return _PLACE / f"{_PREFIX}{strName}.plist"

    def there(self, strName: str) -> bool:
        """Says if the service is set up."""
        return self._file(strName).is_file()

    def runs(self, strName: str) -> bool:
        """Says if the service runs now."""
        try:
            intCode, strOutput = ask(["launchctl", "print", f"system/{_PREFIX}{strName}"])
        except WayError:
            return False
        return intCode == 0 and "state = running" in strOutput

    def _as_owner(self, lstCommands: list[str]) -> None:
        """Runs commands as the owner of the computer, after the Mac asked for the password."""
        strScript = "on run argv\ndo shell script (item 1 of argv) with administrator privileges\nend run"
        try:
            intCode, strOutput = ask(["osascript", "-e", strScript, " && ".join(lstCommands)], dblLimit=600)
        except WayError as excError:
            raise ServiceError(str(excError)) from excError
        if intCode:
            blnNo = "-128" in strOutput
            raise ServiceError("Nothing was changed." if blnNo else f"The Mac did not accept it: {last_line(strOutput)}")

    def turn_on(self, objPlan: Plan, pthNotes: Path) -> None:
        """Puts it in place and starts it."""
        pthNew = pthNotes / "new.plist"
        pthNew.write_bytes(job(objPlan))
        strPlace, strJob = shlex.quote(str(self._file(objPlan.strName))), f"system/{_PREFIX}{objPlan.strName}"
        try:
            self._as_owner(
                [
                    f"(launchctl bootout {strJob} 2>/dev/null; true)",
                    f"install -o root -g wheel -m 644 {shlex.quote(str(pthNew))} {strPlace}",
                    f"launchctl enable {strJob}",
                    f"launchctl bootstrap system {strPlace}",
                ]
            )
        finally:
            pthNew.unlink(missing_ok=True)

    def turn_off(self, objPlan: Plan, pthNotes: Path) -> None:
        """Stops it and removes it."""
        strPlace = shlex.quote(str(self._file(objPlan.strName)))
        self._as_owner([f"(launchctl bootout system/{_PREFIX}{objPlan.strName} 2>/dev/null; true)", f"rm -f {strPlace}"])
