"""A stand-in for the Palworld server, for tests on machines without the real one.

``build`` lays out a server folder whose program is a copy of Python. The app starts it with
``Pal`` as the first argument, so Python runs ``Pal/__main__.py``, which is ``standin_server.py``.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

DEFAULTS = """; This configuration file is a sample of the default server settings.
[/Script/Pal.PalGameWorldSettings]
OptionSettings=(Difficulty=None,ServerName="Default Palworld Server",ServerPassword="",AdminPassword="",RESTAPIEnabled=False,RESTAPIPort=8212)
"""


def build(pthRoot: Path) -> Path:
    """Lays out the server folder."""
    pthBinaries = pthRoot / "Pal" / "Binaries" / "Linux"
    pthBinaries.mkdir(parents=True)
    shutil.copy2(Path(sys.executable).resolve(), pthBinaries / "PalServer-Linux-Shipping")
    # Tells the copied Python where its standard library is.
    (pthBinaries / "pyvenv.cfg").write_text(f"home = {Path(sys.base_prefix) / 'bin'}\n")
    (pthRoot / "PalServer.sh").write_text("#!/bin/sh\n")
    (pthRoot / "DefaultPalWorldSettings.ini").write_text(DEFAULTS)
    shutil.copy2(Path(__file__).with_name("standin_server.py"), pthRoot / "Pal" / "__main__.py")
    return pthRoot
