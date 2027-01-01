"""What a mod on a website looks like to this app, whichever website it is from."""

from __future__ import annotations

import html
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from . import placing
from .judge import Fit

PAGE = 24  # Mods that are shown at once.
SORTS = {"likes": "Most liked", "downloads": "Most downloaded", "updated": "Recently updated", "new": "Newest"}


@dataclass(frozen=True, slots=True)
class Wish:
    """What somebody is looking for."""

    strWords: str = ""
    strCategory: str = ""
    strSort: str = "likes"
    intPage: int = 0


@dataclass(frozen=True, slots=True)
class Found:
    """One mod in the results."""

    strSource: str
    strId: str
    strName: str
    strSummary: str = ""
    strAuthor: str = ""
    strVersion: str = ""
    strCategory: str = ""
    strPicture: str = ""
    strPage: str = ""
    intLikes: int = 0
    intDownloads: int = 0
    dblUpdated: float = 0.0
    enmFit: Fit = Fit.UNKNOWN


@dataclass(frozen=True, slots=True)
class ModFile:
    """One file of a mod that can be downloaded."""

    strId: str
    strName: str
    strVersion: str = ""
    strGroup: str = ""
    strText: str = ""
    intSize: int = 0
    dblAt: float = 0.0
    # The address of the file itself. Empty when the website only gives it to people who are signed in there.
    strAddress: str = ""
    # The page where a person can download it.
    strPage: str = ""
    # The names inside the file, when the website tells them.
    tupInside: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Need:
    """Something else that a mod asks for."""

    strName: str
    strPage: str = ""
    strNote: str = ""


@dataclass(slots=True)
class Details:
    """Everything about one mod that its page tells."""

    objFound: Found
    strText: str = ""
    lstFiles: list[ModFile] = field(default_factory=list)
    lstNeeds: list[Need] = field(default_factory=list)

    @property
    def best(self) -> ModFile | None:
        """The file to offer first. Nothing when there are several to choose from."""
        lstMain = [
            objFile
            for objFile in self.lstFiles
            if objFile.strGroup in ("Main", "") and what_it_is(objFile, self.objFound.strName)[1]
        ]
        return lstMain[0] if len(lstMain) == 1 or (lstMain and lstMain[0].strAddress) else None


def what_it_is(objFile: ModFile, strMod: str) -> tuple[str, bool]:
    """Says what kind of mod a file holds, and whether it can go in a server."""
    if not objFile.tupInside:
        return "The website does not say what is in it", True
    objPlan = placing.sort_out(list(objFile.tupInside), strMod)
    if not objPlan.dicMoves:
        return placing.refuse(objFile.tupInside), False
    return objPlan.kinds, True


@dataclass(frozen=True, slots=True)
class Have:
    """A mod that is installed, to ask a website if there is a newer one."""

    strId: str
    strMod: str
    strFile: str
    strVersion: str = ""


class Source(ABC):
    """A website with mods. Each one is off until somebody turns it on."""

    strId: str
    strName: str
    strHelp: str
    strSite: str

    @abstractmethod
    def find(self, objWish: Wish) -> tuple[int, list[Found]]:
        """Looks for mods. Returns how many there are and one page of them. Raises DownloadError."""

    @abstractmethod
    def details(self, objFound: Found) -> Details:
        """Reads the page of one mod. Raises DownloadError."""

    @abstractmethod
    def categories(self) -> list[str]:
        """The groups that this website sorts its mods into."""

    @abstractmethod
    def newer(self, lstHave: list[Have]) -> dict[str, ModFile]:
        """The newer files for what is installed, by the id of what is installed. Raises DownloadError.

        A file without an id says that there is something newer, but that a person has to choose which file it is.
        """

    def recognize(self, _strMd5: str) -> tuple[Found, ModFile] | None:
        """Says which mod a file is, by its fingerprint. Websites that cannot tell keep this answer."""
        return None


def plain_text(strMarked: str) -> str:
    """Turns the text of a mod page into plain words. Pages are written by strangers, so no marks are kept."""
    strMarked = strMarked.replace("\r\n", "\n")
    strText = re.sub(r"\[(img|youtube|video)[^\]]*\].*?\[/\1\]", "", strMarked, flags=re.IGNORECASE | re.DOTALL)
    strText = re.sub(
        r"<\s*br\s*/?>|</(?:p|div|li|h\d)>|\[/\*\]|\[/?(?:list|center|line)[^\]]*\]", "\n", strText, flags=re.IGNORECASE
    )
    strText = re.sub(r"\[\*\]|<li[^>]*>", "\n- ", strText, flags=re.IGNORECASE)
    strText = html.unescape(re.sub(r"<[^>]{0,2000}>|\[/?[a-zA-Z]{1,10}(?:=[^\]]{0,500})?\]", "", strText))
    strText = re.sub(r"[ \t\xa0\ufeff]+", " ", strText)
    return re.sub(r" ?\n\s*\n\s*", "\n\n", strText).strip()
