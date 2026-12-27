"""A cancel switch and progress line handed to every long job."""

from __future__ import annotations

import threading
from collections.abc import Callable


class Cancelled(Exception):
    pass


class Task:
    def __init__(self, name: str, report: Callable[[Task], None] | None = None, *, can_cancel: bool = True) -> None:
        self.name = name
        self.detail = ""
        self.percent: float | None = None
        self.can_cancel = can_cancel
        self._report = report
        self._stop = threading.Event()
        self.finished = threading.Event()
        self.problem = ""

    def update(self, detail: str | None = None, percent: float | None = None, *, can_cancel: bool | None = None) -> None:
        if detail is not None:
            self.detail = detail
        self.percent = percent
        if can_cancel is not None:
            self.can_cancel = can_cancel
        if self._report:
            self._report(self)

    def cancel(self) -> None:
        if self.can_cancel:
            self._stop.set()

    @property
    def cancelled(self) -> bool:
        return self._stop.is_set()

    def check(self) -> None:
        if self._stop.is_set() and self.can_cancel:
            raise Cancelled

    def sleep(self, seconds: float) -> None:
        """Wait, but leave early when the job is cancelled."""
        self._stop.wait(max(0.0, seconds))
        self.check()
