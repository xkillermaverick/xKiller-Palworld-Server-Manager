"""Asks the real firewalls of a computer that nobody needs, opens a port and looks again. Run it as root on Linux.

python tools/real_firewall.py ufw
"""

from __future__ import annotations

import sys

from xkpal.core import firewall


def main(strName: str) -> int:
    """Opens the game's port and the one of the control panel, and says what the firewall tells before and after."""
    for intPort, strKind in ((8211, "udp"), (8765, "tcp")):
        objBefore = firewall.look(intPort, strKind)
        print(f"{intPort}/{strKind} before:", objBefore, flush=True)
        assert objBefore is not None and objBefore.strName == strName, "Another firewall, or none"
        assert not objBefore.blnOpen, "The port was open already, so this proves nothing"
        firewall.allow(intPort, strKind)
        objAfter = firewall.look(intPort, strKind)
        print(f"{intPort}/{strKind} after:", objAfter, flush=True)
        # ufw does not say it, so there the caller looks at its rules.
        assert strName == "ufw" or objAfter == firewall.Wall(strName, True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
