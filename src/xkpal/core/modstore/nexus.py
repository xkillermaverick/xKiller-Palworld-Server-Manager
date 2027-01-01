"""Nexus Mods, through the interface it offers to other programs: https://graphql.nexusmods.com .

Looking around works without an account. The files themselves are only for people who are signed in on the website.
Its rules ask programs to give their name and version, and not to copy the whole collection.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from ... import APP_NAME, __version__
from ..download import DownloadError, fetch_json
from .goods import PAGE, Details, Found, Have, ModFile, Need, Source, Wish, plain_text
from .judge import judge

ADDRESS = "https://api.nexusmods.com/v2/graphql"
GAME, DOMAIN = 6063, "palworld"
SITE = f"https://www.nexusmods.com/{DOMAIN}"

_SORTS = {"likes": "endorsements", "downloads": "downloads", "updated": "updatedAt", "new": "createdAt"}
_GROUPS = {"MAIN": "Main", "UPDATE": "Update", "OPTIONAL": "Optional", "MISCELLANEOUS": "Extra"}
_CARD = (
    "modId name summary description author version downloads endorsements updatedAt adultContent thumbnailUrl "
    "modCategory{name} tags{name}"
)
_FIND = (
    "query($filter:ModsFilter,$sort:[ModsSort!],$offset:Int,$count:Int)"
    "{mods(filter:$filter,sort:$sort,offset:$offset,count:$count){totalCount nodes{" + _CARD + "}}}"
)
_ONE = (
    "query($mod:ID!,$game:ID!){mod(modId:$mod,gameId:$game){" + _CARD + " modRequirements{nexusRequirements{nodes"
    "{modName notes url}}}} modFiles(modId:$mod,gameId:$game){fileId name version category sizeInBytes date description}}"
)
_KNOWN = (
    "query($md5:String!){fileHash(md5:$md5){gameId modFile{fileId name version category sizeInBytes date "
    "mod{" + _CARD + "}}}}"
)


def moment(strWhen: Any) -> float:
    """A time on the website as seconds, or zero when it cannot be read."""
    try:
        return datetime.fromisoformat(str(strWhen)).timestamp()
    except ValueError:
        return 0.0


def _equal(varValue: Any) -> dict[str, Any]:
    """A condition: exactly this value."""
    return {"value": varValue, "op": "EQUALS"}


class Nexus(Source):
    """The largest collection of Palworld mods."""

    strId = "nexus"
    strName = "Nexus Mods"
    strHelp = "The largest collection. Downloading needs a free account on their website."
    strSite = SITE

    def _ask(self, strQuestion: str, **dicValues: Any) -> dict[str, Any]:
        """Asks the website something and returns the answer."""
        varRaw = fetch_json(
            ADDRESS,
            dicHeaders={"Application-Name": APP_NAME, "Application-Version": __version__},
            varBody={"query": strQuestion, "variables": dicValues},
        )
        dicData = varRaw.get("data") if isinstance(varRaw, dict) else None
        if not isinstance(dicData, dict):
            raise DownloadError("Nexus Mods gave an answer this app does not understand.")
        return dicData

    @staticmethod
    def _found(dicOne: dict[str, Any]) -> Found:
        """One mod from an answer."""
        lstTags = [str(dicTag.get("name") or "") for dicTag in dicOne.get("tags") or []]
        strText = f"{dicOne.get('name')} {dicOne.get('summary')} {plain_text(str(dicOne.get('description') or ''))}"
        strId = str(dicOne["modId"])
        return Found(
            strSource=Nexus.strId,
            strId=strId,
            strName=plain_text(str(dicOne.get("name") or "")),
            strSummary=plain_text(str(dicOne.get("summary") or "")),
            strAuthor=str(dicOne.get("author") or ""),
            strVersion=str(dicOne.get("version") or ""),
            strCategory=str((dicOne.get("modCategory") or {}).get("name") or ""),
            strPicture=str(dicOne.get("thumbnailUrl") or ""),
            strPage=f"{SITE}/mods/{strId}",
            intLikes=int(dicOne.get("endorsements") or 0),
            intDownloads=int(dicOne.get("downloads") or 0),
            dblUpdated=moment(dicOne.get("updatedAt")),
            enmFit=judge(strText, lstTags),
        )

    def find(self, objWish: Wish) -> tuple[int, list[Found]]:
        """Looks for mods. Those for adults are never asked for."""
        dicFilter: dict[str, Any] = {"gameDomainName": _equal(DOMAIN), "adultContent": _equal(False)}
        if objWish.strWords:
            dicFilter["nameStemmed"] = {"value": objWish.strWords, "op": "MATCHES"}
        if objWish.strCategory:
            dicFilter["categoryName"] = _equal(objWish.strCategory)
        dicMods = self._ask(
            _FIND,
            filter=dicFilter,
            sort=[{_SORTS.get(objWish.strSort, "endorsements"): {"direction": "DESC"}}],
            offset=objWish.intPage * PAGE,
            count=PAGE,
        ).get("mods")
        if not isinstance(dicMods, dict):
            raise DownloadError("Nexus Mods could not search for that.")
        lstNodes = [dicOne for dicOne in dicMods.get("nodes") or [] if not dicOne.get("adultContent")]
        return int(dicMods.get("totalCount") or 0), [self._found(dicOne) for dicOne in lstNodes]

    def details(self, objFound: Found) -> Details:
        """Reads the page of one mod, with the names inside its newest files."""
        dicAll = self._ask(_ONE, mod=objFound.strId, game=str(GAME))
        dicMod = dicAll.get("mod")
        if not isinstance(dicMod, dict):
            raise DownloadError("That mod is not on Nexus Mods any more.")
        if dicMod.get("adultContent"):
            raise DownloadError("Mods for adults are not shown here.")
        # Somebody can come with nothing but the number of the mod, from its own address or from what is installed.
        objFound = self._found(dicMod) if dicMod.get("name") and dicMod.get("modId") else objFound
        lstRaw = [dicFile for dicFile in dicAll.get("modFiles") or [] if dicFile.get("category") in _GROUPS]
        lstRaw.sort(key=lambda dicFile: (list(_GROUPS).index(dicFile["category"]), -int(dicFile.get("date") or 0)))
        dicInside = self._inside([int(dicFile["fileId"]) for dicFile in lstRaw[:20]])
        lstFiles = [_file(dicFile, objFound.strId, dicInside.get(int(dicFile["fileId"]), ())) for dicFile in lstRaw]
        dicWants = ((dicMod.get("modRequirements") or {}).get("nexusRequirements") or {}).get("nodes") or []
        lstNeeds = [
            Need(
                str(dicNeed.get("modName") or ""), str(dicNeed.get("url") or ""), plain_text(str(dicNeed.get("notes") or ""))
            )
            for dicNeed in dicWants
            if dicNeed.get("modName")
        ]
        return Details(objFound, plain_text(str(dicMod.get("description") or "")), lstFiles, lstNeeds)

    def _inside(self, lstIds: list[int]) -> dict[int, tuple[str, ...]]:
        """The names inside several files, asked for in one go. A page is fine without them."""
        if not lstIds:
            return {}
        strParts = " ".join(
            f"f{intId}:modFileContents(filter:{{gameId:[{{value:{GAME},op:EQUALS}}],"
            f"fileId:[{{value:{intId},op:EQUALS}}]}},count:200){{totalCount nodes{{filePath}}}}"
            for intId in lstIds
        )
        try:
            dicAll = self._ask("{" + strParts + "}")
        except DownloadError:
            return {}
        return {
            intId: tuple(str(dicOne.get("filePath") or "") for dicOne in dicFile.get("nodes") or [])
            for intId in lstIds
            if isinstance(dicFile := dicAll.get(f"f{intId}"), dict)
        }

    def categories(self) -> list[str]:
        """The groups on the website that make sense for a server, most used first."""
        return [
            "Gameplay",
            "Pals",
            "Utilities",
            "Weapons",
            "Scripts",
            "User Interface",
            "Visuals",
            "Characters",
            "Miscellaneous",
        ]

    def newer(self, lstHave: list[Have]) -> dict[str, ModFile]:
        """The files that took the place of the ones that are installed, asked for in one go."""
        setMods = {int(objHave.strMod) for objHave in lstHave if objHave.strMod.isdigit()}
        if not setMods:
            return {}
        strParts = " ".join(
            f'm{intMod}:modFiles(modId:"{intMod}",gameId:"{GAME}"){{fileId name version category sizeInBytes date}}'
            for intMod in sorted(setMods)
        )
        dicAll = self._ask("{" + strParts + "}")
        dicNewer = {}
        for objHave in lstHave:
            lstRaw = dicAll.get(f"m{objHave.strMod}") or []
            dicMine = next((dicFile for dicFile in lstRaw if str(dicFile.get("fileId")) == objHave.strFile), None)
            if dicMine is None:
                continue
            lstNow = [
                dicFile
                for dicFile in lstRaw
                if dicFile.get("category") in _GROUPS and (dicFile.get("date") or 0) > (dicMine.get("date") or 0)
            ]
            lstSame = [dicFile for dicFile in lstNow if _bare(dicFile.get("name")) == _bare(dicMine.get("name"))]
            if dicMine.get("category") in _GROUPS:
                # Most authors move a file to the old versions when there is a newer one. Some leave all of them
                # where they were, so then only the same file with a higher number counts.
                tupMine = _numbers(dicMine.get("version"))
                lstSame = [dicFile for dicFile in lstSame if _numbers(dicFile.get("version")) > tupMine]
                lstNow = lstSame
            lstMain = [dicFile for dicFile in lstNow if dicFile["category"] == "MAIN"]
            # Another name can be another variant. That is only clear when there is a single one to choose.
            lstBest = lstSame or (lstMain if len(lstMain) == 1 else [])
            if lstBest:
                dicNewer[objHave.strId] = _file(max(lstBest, key=lambda dicFile: dicFile.get("date") or 0), objHave.strMod)
            elif lstNow:
                # There is something newer, but a person has to say which file it is.
                dicNewer[objHave.strId] = ModFile("", "", strPage=f"{SITE}/mods/{objHave.strMod}?tab=files")
        return dicNewer

    def recognize(self, strMd5: str) -> tuple[Found, ModFile] | None:
        """Says which mod a downloaded file is, by its fingerprint. Nothing when the website does not know it."""
        dicAll = self._ask(_KNOWN, md5=strMd5)
        for dicOne in dicAll.get("fileHash") or []:
            dicFile = dicOne.get("modFile") or {}
            if dicOne.get("gameId") == GAME and dicFile.get("mod"):
                return self._found(dicFile["mod"]), _file(dicFile, str(dicFile["mod"]["modId"]))
        return None


def _bare(varName: Any) -> str:
    """The name of a file without its version, to find the same one again."""
    return re.sub(r"v?\d+(?:[._]\d+)*[a-z]?\b|\.(?:zip|rar|7z)$|[^a-z]", "", str(varName or "").lower())


def _numbers(varVersion: Any) -> tuple[int, ...]:
    """The numbers in a version, to see which of two is higher. 1.9 and 1.9-io are equal, because one is a variant."""
    return tuple(int(strNumber) for strNumber in re.findall(r"\d+", str(varVersion or "")))


def _file(dicFile: dict[str, Any], strMod: str, tupInside: tuple[str, ...] = ()) -> ModFile:
    """One file from an answer."""
    return ModFile(
        strId=str(dicFile["fileId"]),
        strName=plain_text(str(dicFile.get("name") or "")),
        strVersion=str(dicFile.get("version") or ""),
        strGroup=_GROUPS.get(str(dicFile.get("category")), "Old"),
        strText=plain_text(str(dicFile.get("description") or "")),
        intSize=int(dicFile.get("sizeInBytes") or 0),
        dblAt=float(dicFile.get("date") or 0),
        strPage=f"{SITE}/mods/{strMod}?tab=files&file_id={dicFile['fileId']}",
        tupInside=tupInside,
    )
