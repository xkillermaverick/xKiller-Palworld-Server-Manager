"""World tools: a list of jobs to choose from, and the one that is open."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import TYPE_CHECKING, NamedTuple

from ..widgets import Door, Group, Page, button

if TYPE_CHECKING:
    from ..window import Window
    from ..worldsteps import Tool

TITLE = "World tools"
TEXT = "Every job works on a copy."


class Job(NamedTuple):
    """One tool in the list."""

    strId: str
    strIcon: str
    strShade: str
    strTitle: str
    strText: str
    # The module and the class, loaded when it is opened. Empty when another page does this.
    strModule: str
    strClass: str


GROUPS: tuple[tuple[str, tuple[Job, ...]], ...] = (
    (
        "Move a world",
        (
            Job(
                "in",
                "server",
                "blue",
                "Import a world",
                "From a co-op game on Steam or the Xbox app, a folder or a zip.",
                "worldmoves",
                "BringIn",
            ),
            Job(
                "out",
                "house",
                "green",
                "Export to a co-op game",
                "Play it alone, or host it for friends.",
                "worldmoves",
                "TakeOut",
            ),
            Job(
                "across",
                "arrow-left-right",
                "teal",
                "Move a world between Steam and the Xbox app",
                "Both ways, with everybody's characters and Pals.",
                "worldmoves",
                "Across",
            ),
        ),
    ),
    (
        "Maintenance",
        (
            Job(
                "edit",
                "pencil",
                "blue",
                "Save editor",
                "Players, Pals and items.",
                "worldedit.screen",
                "SaveEditor",
            ),
            Job(
                "breed",
                "egg",
                "yellow",
                "Breeding",
                "Which parents a Pal needs.",
                "breeding",
                "Breeding",
            ),
            Job(
                "repair",
                "hammer",
                "orange",
                "Check and repair",
                "Finds and repairs damaged files.",
                "worldcare",
                "Repair",
            ),
            Job(
                "give",
                "user",
                "purple",
                "Transfer a character",
                "When somebody suddenly starts as a new player.",
                "worldcare",
                "HandOver",
            ),
            Job(
                "linked",
                "link",
                "indigo",
                "Linked accounts",
                "The character follows, from Steam to the Xbox app and back.",
                "worldcare",
                "Linked",
            ),
        ),
    ),
    (
        "Files",
        (
            Job(
                "text",
                "file-text",
                "gray",
                "Convert a save",
                "And back, for changes by hand.",
                "worldcare",
                "Convert",
            ),
            Job(
                "other",
                "pencil-ruler",
                "indigo",
                "PalworldSaveTools",
                "Another editor, also for guilds and bases.",
                "worldcare",
                "OtherEditor",
            ),
            Job(
                "rules",
                "sliders-horizontal",
                "pink",
                "Co-op world rules",
                "In World settings, use settings from a WorldOption.sav, change them, and save a copy as one.",
                "",
                "world",
            ),
        ),
    ),
)


class WorldTools(Page):
    """The page. It shows either the list or one tool."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the list. A tool is only built when it is opened."""
        super().__init__(TITLE, TEXT)
        self.frmWindow = frmWindow
        self.btnBack = button("All world tools", self.close_tool)
        self.layTop.addWidget(self.btnBack)
        self.btnBack.hide()
        self.lstGroups = []
        for strTitle, tupJobs in GROUPS:
            pnlGroup = Group(strTitle)
            for objJob in tupJobs:
                pnlGroup.add(Door(objJob.strIcon, objJob.strShade, objJob.strTitle, objJob.strText, self._opener(objJob)))
            self.lstGroups.append(self.add(pnlGroup))
        self.wgtTool: Tool | None = None
        self.finish()

    def _opener(self, objJob: Job) -> Callable[[], None]:
        """What pressing a line does."""
        return lambda: self.open_tool(objJob)

    def open_tool(self, objJob: Job) -> None:
        """Shows one tool instead of the list."""
        if not objJob.strModule:
            self.frmWindow.open(objJob.strClass)
            return
        self.close_tool()
        for wgtGroup in self.lstGroups:
            wgtGroup.hide()
        typTool = getattr(importlib.import_module(f"xkpal.ui.{objJob.strModule}"), objJob.strClass)
        wgtTool: Tool = typTool(self.frmWindow)
        self.wgtTool = wgtTool
        self.layBody.insertWidget(self.layBody.count() - 1, wgtTool)
        self.set_title(objJob.strTitle)
        self.set_text(objJob.strText)
        self.btnBack.show()
        self.verticalScrollBar().setValue(0)
        wgtTool.refresh()

    def close_tool(self) -> None:
        """Goes back to the list."""
        if self.wgtTool is not None:
            self.wgtTool.closed()
            self.wgtTool.setParent(None)
            self.wgtTool.deleteLater()
            self.wgtTool = None
        for wgtGroup in self.lstGroups:
            wgtGroup.show()
        self.set_title()
        self.set_text(TEXT)
        self.btnBack.hide()

    def refresh(self) -> None:
        """Lets the open tool look at its job."""
        if self.wgtTool is not None:
            self.wgtTool.refresh()

    def show_detail(self, strName: str) -> None:
        """Opens a tool by its short name or its title."""
        for _strTitle, tupJobs in GROUPS:
            for objJob in tupJobs:
                if strName in (objJob.strId, objJob.strTitle):
                    self.open_tool(objJob)


create = WorldTools
