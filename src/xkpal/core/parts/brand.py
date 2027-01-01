"""Tells the window when the brand of a business begins or ends. What belongs to it is in ``core/brand.py``."""

from __future__ import annotations

from ..engine import Engine
from ..features import BaseRuntime
from ..logo import LogoChanged


class Branding(BaseRuntime):
    """Only says that the logo is another one now."""

    def start(self) -> None:
        """The brand begins, or comes back with a license."""
        self.objEngine.objBus.publish(LogoChanged())

    def stop(self) -> None:
        """It was turned off, or the license is over."""
        self.objEngine.objBus.publish(LogoChanged())


def create(objEngine: Engine) -> Branding:
    """Makes this part."""
    return Branding(objEngine)
