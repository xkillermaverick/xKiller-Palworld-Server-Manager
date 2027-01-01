"""The backups of a website: what there is, one more, and how it goes back to one."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QWidget

from ..core import text
from ..core.language import shown
from ..core.settings import WebsiteSettings
from ..core.tasks import Task
from ..core.websites import copies
from .links import show_place
from .websitecheck import Sheet, across
from .widgets import Ask, Group, Icon, Line, button, label

if TYPE_CHECKING:
    from ..core.parts.websites import Websites
    from .window import Window

_WHY = {copies.BY_HAND: "Manual", copies.BEFORE: "Before a restore", copies.UPDATE: "Before an update", "": "Scheduled"}


class WebsiteCopies(Sheet):
    """The list. What takes a while happens on the page, where it can be watched and stopped."""

    def __init__(
        self,
        frmWindow: Window,
        objWork: Websites,
        objSite: WebsiteSettings,
        fncStart: Callable[[Callable[[Task], object], str], None],
    ) -> None:
        """``fncStart`` begins a job on the page, and says the words when it went well."""
        super().__init__(frmWindow, "Backups")
        self.objWork, self.objSite, self.fncStart = objWork, objSite, fncStart
        self.pnlList = Group("")
        self.layInside.addWidget(self.pnlList)
        strNote = "Each one has the files and the database in it." if objSite.strDatabase else ""
        if strNote:
            self.layInside.addWidget(label(strNote, "soft"))
        self._show()

    def _show(self) -> None:
        """Draws the list again."""
        self.pnlList.empty()
        lstAll = copies.all_in(self.objWork.kept(self.objSite))
        for objCopy in lstAll:
            self.pnlList.add(self._line(objCopy))
        if not lstAll:
            self.pnlList.add(label("No backups yet.", "soft"))
        btnFolder = button("Open folder", self._open)
        btnFolder.setEnabled(bool(lstAll))
        self.pnlList.add_row(button("Back up now", self._make, "primary"), btnFolder, 1, blnJoined=not lstAll)
        self.fit_list()

    def _line(self, objCopy: copies.Copy) -> Line:
        """One backup, with what can be done with it."""
        strWhen = text.when(objCopy.dblMadeAt)
        wgtButtons = QWidget()
        layButtons = across(wgtButtons)
        btnBack = button("Restore", lambda: self._restore(objCopy))
        btnGone = button("Delete", lambda: self._delete(objCopy))
        for btnOne in (btnBack, btnGone):
            btnOne.setAccessibleDescription(shown(strWhen))
            layButtons.addWidget(btnOne)
        return Line(
            strWhen,
            f"{_WHY[objCopy.strWhy]} · {text.size(objCopy.intSize)}",
            wgtButtons,
            wgtLead=Icon("archive", "soft", 18),
        )

    def _open(self) -> None:
        """Shows the files."""
        show_place(self.objWork.kept(self.objSite))

    def _make(self) -> None:
        """Makes one more."""
        self.accept()
        self.fncStart(lambda objTask: self.objWork.copy_now(self.objSite, objTask), "Backup finished")

    def _restore(self, objCopy: copies.Copy) -> None:
        """Goes back to one, after asking."""
        if Ask.sure(
            self,
            f"Go back to {text.when(objCopy.dblMadeAt)}?",
            "The website is backed up first. Nobody can open it until this is done.",
            "Restore",
        ):
            self.accept()
            # The event already says when it is done.
            self.fncStart(lambda objTask: self.objWork.put_back(self.objSite, objCopy, objTask), "")

    def _delete(self, objCopy: copies.Copy) -> None:
        """Deletes one, after asking."""
        if Ask.sure(self, f"Delete the backup from {text.when(objCopy.dblMadeAt)}?", "", "Delete", blnDanger=True):
            self.frmWindow.objBridge.attempt(objCopy.pthFile.unlink)
            self._show()


def show(
    frmWindow: Window,
    objWork: Websites,
    objSite: WebsiteSettings,
    fncStart: Callable[[Callable[[Task], object], str], None],
) -> None:
    """Shows the backups of a website."""
    WebsiteCopies(frmWindow, objWork, objSite, fncStart).exec()
