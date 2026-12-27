"""The virus scanners this app can work with. Each one has its own file, so another can be added beside them."""

from __future__ import annotations

from .base import Answer, Said, Scanner, ScannerError, Threat
from .clamav import ClamAv
from .defender import Defender
from .virustotal import VirusTotal

__all__ = ["Answer", "ClamAv", "Defender", "Said", "Scanner", "ScannerError", "Threat", "VirusTotal"]
