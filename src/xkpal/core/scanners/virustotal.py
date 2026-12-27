"""VirusTotal: asks about seventy scanners what they know about a file, by its fingerprint only.

The file itself is never sent. It needs the user's own free key, which allows 4 questions a minute.
"""

from __future__ import annotations

import threading
import time
import urllib.error

from ..download import DownloadError, fetch_json
from ..tasks import Task
from .base import Answer, Said, ScannerError

ADDRESS = "https://www.virustotal.com/api/v3/files/"
PAGE = "https://www.virustotal.com/gui/file/"
KEY_PAGE = "https://www.virustotal.com/gui/my-apikey"
A_MINUTE = 4
LONGEST_WAIT = 65.0


class VirusTotal:
    """Looks a file up at VirusTotal."""

    strId = "virustotal"
    strName = "VirusTotal"

    def __init__(self) -> None:
        """Starts without having asked anything."""
        self._lstAsked: list[float] = []
        self._lckAsk = threading.Lock()

    def _wait(self, objTask: Task) -> None:
        """Keeps to the number of questions a free key may ask."""
        while True:
            with self._lckAsk:
                dblNow = time.monotonic()
                self._lstAsked = [dblAt for dblAt in self._lstAsked if dblNow - dblAt < 60]
                if len(self._lstAsked) < A_MINUTE:
                    self._lstAsked.append(dblNow)
                    return
                dblWait = 60 - (dblNow - self._lstAsked[0])
            objTask.sleep(min(dblWait + 0.1, LONGEST_WAIT))

    def look_up(self, strSha256: str, strKey: str, intEngines: int, objTask: Task) -> Said:
        """What the scanners there say. It only counts as found when enough of them agree, because single ones err often."""
        if not strKey:
            raise ScannerError("It needs your own free key.")
        self._wait(objTask)
        try:
            varAnswer = fetch_json(ADDRESS + strSha256, dicHeaders={"x-apikey": strKey})
        except DownloadError as excError:
            excCause = excError.__cause__
            intCode = excCause.code if isinstance(excCause, urllib.error.HTTPError) else 0
            if intCode == 404:
                return Said(self.strName, Answer.UNSURE, "It has never seen this file.")
            if intCode in (401, 403):
                raise ScannerError("It does not accept your key.") from excError
            if intCode == 429:
                raise ScannerError("Your key has no questions left for now.") from excError
            raise ScannerError(str(excError)) from excError
        try:
            dicCount = varAnswer["data"]["attributes"]["last_analysis_stats"]
            intBad = int(dicCount.get("malicious", 0)) + int(dicCount.get("suspicious", 0))
            intAll = intBad + int(dicCount.get("undetected", 0)) + int(dicCount.get("harmless", 0))
        except (KeyError, TypeError, ValueError, AttributeError) as excError:
            raise ScannerError("Its answer could not be read.") from excError
        strWords = f"{intBad} of {intAll} scanners there warn about it."
        return Said(self.strName, Answer.FOUND if intBad >= intEngines else Answer.CLEAN, strWords)
