"""How one manager says for whom it asks: somebody who signed in at its website and may do only some things here.

The note can only take rights away. Whoever writes it already has the key of a manager, and never gets more than that.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field

from ..access import ALL, Person
from .managers import Manager

HEADER = "X-Palworld-As"
_LONGEST = 4000


@dataclass(slots=True)
class Acting(Manager):
    """Another manager that asks for one of its people."""

    objBehind: Manager = field(default_factory=Manager)
    setOnly: frozenset[str] = frozenset()
    intPlayers: int = 0


def note(strId: str, objPerson: Person) -> str:
    """What goes along with a question: who asks, and what they may do."""
    dicNote = {
        "id": strId,
        "name": objPerson.strName,
        "rights": sorted(objPerson.setRights),
        "players": objPerson.intPlayers,
    }
    return base64.urlsafe_b64encode(json.dumps(dicNote).encode()).decode()


def read(objBehind: Manager, strNote: str) -> Acting | None:
    """The person in a note. None when it cannot be read, and then nobody gets in."""
    try:
        dicNote = json.loads(base64.urlsafe_b64decode(strNote[:_LONGEST].encode()))
        return Acting(
            strId=f"{objBehind.strId}:{str(dicNote['id'])[:40]}",
            strName=str(dicNote["name"])[:120],
            strRole=objBehind.strRole,
            objBehind=objBehind,
            setOnly=frozenset(ALL) & {str(strRight) for strRight in dicNote["rights"]},
            intPlayers=max(0, int(dicNote["players"])),
        )
    except (ValueError, KeyError, TypeError):
        return None
