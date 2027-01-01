"""Thunderstore, which gives every file to everybody without an account: https://thunderstore.io/api/docs/ ."""

from __future__ import annotations

import io
import re
import time
import zipfile
from dataclasses import replace
from typing import Any
from urllib.parse import quote

from ..download import DownloadError, fetch_bytes, fetch_json
from .goods import PAGE, Details, Found, Have, ModFile, Need, Source, Wish, plain_text
from .judge import judge
from .nexus import moment

SITE = "https://thunderstore.io/c/palworld/"
LIST = "https://thunderstore.io/c/palworld/api/v1/package/"
README = "https://thunderstore.io/api/experimental/package/{}/{}/{}/readme/"
FRESH = 600  # Seconds for which the list is used again.
_TAIL = 256 * 1024  # How much of the end of a file is read, which is where a ZIP file says what is in it.


class Thunder(Source):
    """A small collection for Palworld, but everything in it can be downloaded right here."""

    strId = "thunderstore"
    strName = "Thunderstore"
    strHelp = "A small collection. No account is needed."
    strSite = SITE

    def __init__(self) -> None:
        """Starts without a list."""
        self._lstAll: list[dict[str, Any]] = []
        self._dblRead = 0.0
        self._dicInside: dict[str, tuple[str, ...]] = {}  # The names inside each file that somebody looked at.

    def _packages(self) -> list[dict[str, Any]]:
        """The whole list, without what its authors gave up, what is for adults, and mod managers for players."""
        if not self._lstAll or time.monotonic() - self._dblRead > FRESH:
            varRaw = fetch_json(LIST, intLimit=32 * 1024 * 1024)
            if not isinstance(varRaw, list):
                raise DownloadError("Thunderstore gave an answer this app does not understand.")
            self._lstAll = [
                dicOne
                for dicOne in varRaw
                if dicOne.get("versions")
                and not dicOne.get("is_deprecated")
                and not dicOne.get("has_nsfw_content")
                and not ("Tools" in dicOne.get("categories", ()) and "Mods" not in dicOne["categories"])
                and "mod manager" not in str(dicOne["versions"][0].get("description")).lower()
            ]
            self._dblRead = time.monotonic()
        return self._lstAll

    @staticmethod
    def _found(dicOne: dict[str, Any], strText: str = "") -> Found:
        """One package from the list."""
        dicNew = dicOne["versions"][0]
        strWords = str(dicNew.get("description") or "")
        return Found(
            strSource=Thunder.strId,
            strId=str(dicOne["full_name"]),
            strName=str(dicOne.get("name") or "").replace("_", " "),
            strSummary=strWords,
            strAuthor=str(dicOne.get("owner") or ""),
            strVersion=str(dicNew.get("version_number") or ""),
            strCategory=next((strName for strName in dicOne.get("categories") or [] if strName != "Mods"), "Mods"),
            strPicture=str(dicNew.get("icon") or ""),
            strPage=str(dicOne.get("package_url") or SITE),
            intLikes=int(dicOne.get("rating_score") or 0),
            intDownloads=sum(int(dicVersion.get("downloads") or 0) for dicVersion in dicOne["versions"]),
            dblUpdated=moment(dicOne.get("date_updated")),
            enmFit=judge(f"{strWords} {strText}"),
        )

    def find(self, objWish: Wish) -> tuple[int, list[Found]]:
        """Looks in the list, which is small enough to be read as a whole."""
        lstWords = objWish.strWords.lower().split()
        lstFound = []
        for dicOne in self._packages():
            objFound = self._found(dicOne)
            strAll = f"{objFound.strName} {objFound.strAuthor} {objFound.strSummary}".lower()
            blnGroup = not objWish.strCategory or objWish.strCategory in dicOne.get("categories", ())
            if blnGroup and all(strWord in strAll for strWord in lstWords):
                lstFound.append((objFound, moment(dicOne.get("date_created"))))
        dicOrder = {
            "downloads": lambda tupOne: tupOne[0].intDownloads,
            "updated": lambda tupOne: tupOne[0].dblUpdated,
            "new": lambda tupOne: tupOne[1],
        }
        lstFound.sort(key=dicOrder.get(objWish.strSort, lambda tupOne: tupOne[0].intLikes), reverse=True)
        intStart = objWish.intPage * PAGE
        return len(lstFound), [objFound for objFound, _ in lstFound[intStart : intStart + PAGE]]

    def _package(self, strId: str) -> dict[str, Any]:
        """One package by its name."""
        for dicOne in self._packages():
            if dicOne["full_name"] == strId:
                return dicOne
        raise DownloadError("That mod is not on Thunderstore any more.")

    @staticmethod
    def _file(dicOne: dict[str, Any], intIndex: int = 0) -> ModFile:
        """One version of a package as a file."""
        dicVersion = dicOne["versions"][intIndex]
        strAddress = str(dicVersion.get("download_url") or "")
        return ModFile(
            strId=str(dicVersion.get("full_name")),
            strName=str(dicOne.get("name") or "").replace("_", " "),
            strVersion=str(dicVersion.get("version_number") or ""),
            strGroup="Old" if intIndex else "Main",
            intSize=int(dicVersion.get("file_size") or 0),
            dblAt=moment(dicVersion.get("date_created")),
            # Only their own address is used, whatever the list says.
            strAddress=strAddress if strAddress.startswith("https://thunderstore.io/") else "",
            strPage=str(dicOne.get("package_url") or SITE),
        )

    def details(self, objFound: Found) -> Details:
        """Reads the page of one package. The three newest versions are offered."""
        dicOne = self._package(objFound.strId)
        dicNew = dicOne["versions"][0]
        try:
            dicText = fetch_json(README.format(*(quote(strPart) for strPart in self._name(dicOne))))
            strText = _from_markdown(str(dicText.get("markdown") or "")) if isinstance(dicText, dict) else ""
        except DownloadError:
            strText = ""
        lstFiles = [self._file(dicOne, intIndex) for intIndex in range(min(3, len(dicOne["versions"])))]
        lstFiles[0] = replace(lstFiles[0], tupInside=self._inside(lstFiles[0]))
        lstNeeds = [self._need(str(strNeed)) for strNeed in dicNew.get("dependencies") or []]
        objFresh = self._found(dicOne, strText)
        return Details(objFresh, strText or objFresh.strSummary, lstFiles, lstNeeds)

    def _inside(self, objFile: ModFile) -> tuple[str, ...]:
        """The names inside a file. Only its end is fetched. A page is fine without them."""
        if objFile.strId not in self._dicInside and objFile.strAddress:
            try:
                bytEnd = fetch_bytes(objFile.strAddress, dicHeaders={"Range": f"bytes=-{_TAIL}"}, dblTimeout=15)
                with zipfile.ZipFile(io.BytesIO(bytEnd)) as filEnd:
                    self._dicInside[objFile.strId] = tuple(filEnd.namelist()[:5000])
            except (DownloadError, zipfile.BadZipFile, ValueError, OSError):
                return ()
        return self._dicInside.get(objFile.strId, ())

    @staticmethod
    def _name(dicOne: dict[str, Any]) -> tuple[str, str, str]:
        """The three parts of a package's address."""
        return str(dicOne["owner"]), str(dicOne["name"]), str(dicOne["versions"][0]["version_number"])

    @staticmethod
    def _need(strNeed: str) -> Need:
        """Another package that has to be there, such as "localcc-ReplicationEnabler-1.0.2"."""
        strOwner, _, strRest = strNeed.partition("-")
        strName = strRest.rpartition("-")[0]
        if strName == "unreal_shimloader":
            return Need("UE4SS", "https://github.com/Okaetsu/RE-UE4SS")
        return Need(strName.replace("_", " "), f"{SITE}p/{quote(strOwner)}/{quote(strName)}/")

    def categories(self) -> list[str]:
        """The groups that are used at the moment."""
        return sorted(
            {strName for dicOne in self._packages() for strName in dicOne.get("categories", ()) if strName != "Mods"}
        )

    def newer(self, lstHave: list[Have]) -> dict[str, ModFile]:
        """Compares what is installed with the first version of each package, which is the newest."""
        dicAll = {dicOne["full_name"]: dicOne for dicOne in self._packages()}
        return {
            objHave.strId: self._file(dicAll[objHave.strMod])
            for objHave in lstHave
            if objHave.strMod in dicAll and dicAll[objHave.strMod]["versions"][0].get("full_name") != objHave.strFile
        }


def _from_markdown(strMarked: str) -> str:
    """Takes the marks out of a text, and leaves the words."""
    strText = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", strMarked)
    strText = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", strText)
    strText = re.sub(r"^\s{0,3}(?:#{1,6}\s+|```.*$|>\s?)", "", strText, flags=re.MULTILINE)
    return plain_text(re.sub(r"\*\*|__|`", "", strText))
