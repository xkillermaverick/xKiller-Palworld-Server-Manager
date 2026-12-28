"""What a test run found out. The last one is kept, so that the same version is not tried again and again."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from pathlib import Path

from ..files import read_json, write_json


@dataclass(slots=True)
class Verdict:
    """One test run."""

    dblAt: float = 0.0
    # The build that was tried, and which mods were there.
    strBuild: str = ""
    strMods: str = ""
    blnGood: bool = False
    # The version's own name, how many seconds it took to answer, and how fast it ran.
    strVersion: str = ""
    dblSeconds: float = 0.0
    intFps: int = 0
    # What went wrong, in one sentence, and the mod that is to blame when it could be found.
    strProblem: str = ""
    strCulprit: str = ""

    def about(self, strBuild: str, strMods: str) -> bool:
        """Says if this is an answer about the same build with the same mods."""
        return bool(strBuild) and (self.strBuild, self.strMods) == (strBuild, strMods)

    @property
    def words(self) -> str:
        """The answer in one sentence."""
        if self.blnGood:
            return f"It started in {round(self.dblSeconds)} seconds and ran at {self.intFps} fps."
        if self.strCulprit:
            return f"It does not run with the mod {self.strCulprit}."
        return self.strProblem

    def keep(self, pthFile: Path) -> None:
        """Writes it down."""
        write_json(pthFile, asdict(self))

    @classmethod
    def read(cls, pthFile: Path) -> Verdict | None:
        """The last one. A damaged file counts as none."""
        varFound = read_json(pthFile)
        if not isinstance(varFound, dict):
            return None
        dicTypes = {objField.name: type(objField.default) for objField in fields(cls)}
        dicFit = {
            strName: varFound[strName] for strName, typKind in dicTypes.items() if type(varFound.get(strName)) is typKind
        }
        return cls(**dicFit) if len(dicFit) == len(dicTypes) else None
