"""A cancel switch and progress line handed to every long job."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .transfers import Transfers


class Cancelled(Exception):
    """The user cancelled the job."""

    pass


class Task:
    """A job that takes a while: its progress, and the wish to stop it."""

    def __init__(self, strName: str, fncReport: Callable[[Task], None] | None = None, *, blnCanCancel: bool = True) -> None:
        """Describes a new job. fncReport is called at every change."""
        self.strName = strName
        self.strDetail = ""
        self.dblPercent: float | None = None
        self.blnCanCancel = blnCanCancel
        self._fncReport = fncReport
        self._objStop = threading.Event()
        self.objFinished = threading.Event()
        self.strProblem = ""
        # The app's list of transfers. Downloads of this job show themselves there.
        self.objTransfers: Transfers | None = None

    def update(
        self, strDetail: str | None = None, dblPercent: float | None = None, *, blnCanCancel: bool | None = None
    ) -> None:
        """Reports what the job is doing now."""
        if strDetail is not None:
            self.strDetail = strDetail
        self.dblPercent = dblPercent
        if blnCanCancel is not None:
            self.blnCanCancel = blnCanCancel
        if self._fncReport:
            self._fncReport(self)

    def cancel(self) -> None:
        """Asks the job to stop, if it still can."""
        if self.blnCanCancel:
            self._objStop.set()

    @property
    def cancelled(self) -> bool:
        """Says if the job was asked to stop."""
        return self._objStop.is_set()

    def check(self) -> None:
        """Ends the job here if it was asked to stop."""
        if self._objStop.is_set() and self.blnCanCancel:
            raise Cancelled

    def sleep(self, dblSeconds: float) -> None:
        """Wait, but leave early when the job is cancelled."""
        self._objStop.wait(max(0.0, dblSeconds))
        self.check()
