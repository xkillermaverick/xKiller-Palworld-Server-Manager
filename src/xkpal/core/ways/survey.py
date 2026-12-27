"""Looks at what this computer has, so that the page can say which ways to run a server work here."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..layout import CAN_HOST, LINUX, WINDOWS
from .container import TOOLS, Tool, find_tool
from .kept import find_keepers
from .sandbox import Bubble, why_not
from .wine import Wine, find_wines


@dataclass(frozen=True, slots=True)
class ToolState:
    """Docker or Podman: whether it is here, and what keeps it from working."""

    strId: str
    strTitle: str
    strProgram: str
    strProblem: str

    @property
    def ready(self) -> bool:
        """Says if a container can be started now."""
        return bool(self.strProgram) and not self.strProblem

    @property
    def asleep(self) -> bool:
        """Says if it only has to be started, which this app can do on Windows and on a Mac."""
        return bool(self.strProgram and self.strProblem) and not LINUX


@dataclass(frozen=True, slots=True)
class Survey:
    """Everything that was found."""

    tupTools: tuple[ToolState, ...]
    tupWines: tuple[Wine, ...]
    # Programs that already look after the server in this folder: the kind, its name and a title.
    tupKept: tuple[tuple[str, str, str], ...]
    # Why the sandbox does not work here, or nothing.
    strSandbox: str
    blnSandboxMissing: bool

    def tool(self, strWanted: str) -> ToolState | None:
        """The tool that is used: the chosen one, or the first that is here."""
        lstFitting = [objTool for objTool in self.tupTools if strWanted in ("", objTool.strId)]
        return next((objTool for objTool in lstFitting if objTool.strProgram), None)

    def status(self, strWay: str, strTool: str = "") -> str:
        """One or two words about a way."""
        if strWay == "direct":
            return "Works here" if CAN_HOST else "Not on a Mac"
        if strWay == "wine":
            return "Works here" if self.tupWines else "Not installed"
        if strWay == "container":
            objTool = self.tool(strTool)
            if objTool is None:
                return "Not installed"
            return "Works here" if objTool.ready else "Not running"
        return "Found one" if self.tupKept else ""


def look_around(strFolder: str = "") -> Survey:
    """Looks for everything. This asks other programs, so it takes a moment."""
    lstTools = []
    for strId in TOOLS:
        strProgram = find_tool(strId)
        lstTools.append(ToolState(strId, strId.capitalize(), strProgram, Tool(strProgram).problem() if strProgram else ""))
    strSandbox, blnMissing = why_not(), False
    if not strSandbox and not WINDOWS:
        objFence = Bubble(Path(strFolder or "/"), [])
        blnMissing = not objFence.strProgram
        strSandbox = objFence.problem()
    return Survey(tuple(lstTools), tuple(find_wines()), tuple(find_keepers(strFolder)), strSandbox, blnMissing)
