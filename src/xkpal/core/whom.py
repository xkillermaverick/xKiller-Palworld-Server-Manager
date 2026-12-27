"""Who asked for what is happening now, so that the event log can say it.

It is set once where an order comes in, and goes along into every thread that order starts.
"""

from __future__ import annotations

import contextlib
import contextvars
from collections.abc import Callable, Iterator

# The person at this computer. What the app does by itself has no name.
YOU = "You"

_varWho: contextvars.ContextVar[str] = contextvars.ContextVar("who", default="")


def who() -> str:
    """The name of who asked, or nothing when the app does it by itself."""
    return _varWho.get()


@contextlib.contextmanager
def asked_by(strWho: str) -> Iterator[None]:
    """Everything done inside was asked for by this person or part of the app."""
    objToken = _varWho.set(" ".join(strWho.split())[:80])
    try:
        yield
    finally:
        _varWho.reset(objToken)


def carry[**P, T](fncWork: Callable[P, T]) -> Callable[P, T]:
    """Wraps work for another thread, so that it still knows who asked."""
    objContext = contextvars.copy_context()

    def run(*tupArguments: P.args, **dicOptions: P.kwargs) -> T:
        """Does the work as if the first thread did it."""
        return objContext.run(fncWork, *tupArguments, **dicOptions)

    return run
