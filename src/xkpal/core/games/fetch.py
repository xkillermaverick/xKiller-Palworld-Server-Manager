"""Gets a server that Steam does not have, or a part of it: from its maker, from GitHub, or from where its maker says.

Only https, and only plain files: nothing that was fetched is started here. An archive is opened beside the game first,
and nothing in it may lie outside of the folder. What the server and its people made is never overwritten: its settings,
its lists of people and its worlds. What was fetched is noted beside the game, so that only what is new is fetched again.
A server that needs Java gets a copy of its own into its folder, so that each one has the version it needs.
"""

from __future__ import annotations

import contextlib
import fnmatch
import hashlib
import json
import platform
import re
import shutil
import subprocess
import tarfile
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from .. import files
from ..download import DownloadError, download, fetch_bytes, fetch_json, peek
from ..layout import MAC, WINDOWS
from ..tasks import Task
from . import sheets, words
from .catalog import SYSTEM, Game, Step

NOTES = ".outpost-fetched.json"
_PART, _OPENED = ".outpost-download", ".outpost-opening"
_LARGEST = 60 * 1024**3
_MOJANG = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
_ASSET = re.compile(r"\$\.assets\[\?\(@\.name =~ /(?P<fits>.+)/\)\]\.browser_download_url")
_WAY = re.compile(r"\['(?P<name>[^']+)'\]|\[(?P<at>\d+)\]|\.(?P<word>[^.\[\]]+)")
# Lists of people that a server keeps itself.
_LISTS = re.compile(
    r"(allowlist|whitelist|permissions|ops|banned-.*|banlist|bans|admins|adminlist|server-adminlist|server-whitelist)"
    r"\.(json|txt|xml|cfg)",
    re.IGNORECASE,
)


class FetchError(RuntimeError):
    """The server could not be fetched, in words the user can read."""


def pick(varIs: Any, strWay: str) -> str:
    """One place in an answer: $.a[0].b, "keys" for the first name in it, or the file of a GitHub version that fits."""
    if strWay == "keys":
        return next(iter(varIs), "") if isinstance(varIs, dict) else ""
    if mchAsset := _ASSET.fullmatch(strWay):
        for dicFile in varIs.get("assets") or () if isinstance(varIs, dict) else ():
            if re.search(mchAsset["fits"], str(dicFile.get("name", ""))):
                return str(dicFile.get("browser_download_url", ""))
        return ""
    for mchStep in _WAY.finditer(strWay):
        if mchStep["at"]:
            varIs = varIs[int(mchStep["at"])] if isinstance(varIs, list) and int(mchStep["at"]) < len(varIs) else None
        else:
            varIs = varIs.get(mchStep["name"] or mchStep["word"]) if isinstance(varIs, dict) else None
    return varIs if isinstance(varIs, str) else ""


def _address(objStep: Step) -> tuple[str, str]:
    """The address of a step, and the name of the file there."""
    strIs = objStep.strFrom
    if objStep.strDo == "git":
        dicNewest = fetch_json(f"https://api.github.com/repos/{objStep.strFrom}/releases/latest", intLimit=16 * 1024**2)
        lstFiles = dicNewest.get("assets") or [] if isinstance(dicNewest, dict) else []
        dicNames = {str(dicFile.get("name", "")): str(dicFile.get("browser_download_url", "")) for dicFile in lstFiles}
        strWhat = objStep.strWhat or ("win(?!.*darwin)" if WINDOWS else "linux")
        strName = next((strOne for strOne in dicNames if strOne.casefold() == strWhat.casefold()), "")
        strName = strName or next((strOne for strOne in dicNames if re.search(strWhat, strOne, re.IGNORECASE)), "")
        strIs = dicNames.get(strName, "")
    elif objStep.strDo == "jq":
        strIs = pick(fetch_json(objStep.strFrom, intLimit=16 * 1024**2), objStep.strWhat)
    elif objStep.strDo == "page":
        mchIs = re.search(objStep.strWhat, fetch_bytes(objStep.strFrom).decode("utf-8", "replace"))
        strIs = (mchIs[1] if mchIs.groups() else mchIs[0]) if mchIs else ""
    if strIs and objStep.strAs:
        strIs = objStep.strAs.replace("{0}", quote(strIs, safe=""))
    if not strIs.startswith("https://"):
        return "", ""
    return strIs, unquote(urlsplit(strIs).path).rpartition("/")[2]


def _inside(pthRoot: Path, strPath: str) -> Path:
    """A place in the folder of the game. One that leads out of it ends everything."""
    pthAt = (pthRoot / strPath.replace("\\", "/")).resolve()
    if not pthAt.is_relative_to(pthRoot.resolve()):
        raise ValueError(strPath)
    return pthAt


def _unpack(pthPacked: Path, pthTo: Path) -> None:
    """Opens an archive into an empty folder. Python's own means never write outside of it."""
    with pthPacked.open("rb") as filPacked:
        bytHead = filPacked.read(4)
    if bytHead[:2] == b"PK":
        with files.open_zip(pthPacked) as filZip:
            filZip.extractall(pthTo)  # noqa: S202 - Python keeps every name inside of the folder.
        return
    with contextlib.suppress(tarfile.ReadError), tarfile.open(pthPacked) as filTar:
        filTar.extractall(pthTo, filter="data")
        return
    # shortcut: .7z goes to the "tar" of Windows or a 7z that is there. A Python part for it if more games pack this way.
    strTool = shutil.which("7z") or shutil.which("7zz")
    lstCommand = (
        [strTool, "x", f"-o{pthTo}", "-y", str(pthPacked)] if strTool else ["tar", "-xf", str(pthPacked), "-C", str(pthTo)]
    )
    intFlags = subprocess.CREATE_NO_WINDOW if WINDOWS else 0
    prcDone = subprocess.run(lstCommand, capture_output=True, timeout=1800, check=False, creationflags=intFlags)
    if prcDone.returncode:
        raise FetchError("The archive could not be opened. Install 7-Zip and try again.")


class Fetcher:
    """Gets everything for one server."""

    def __init__(self, objGame: Game, pthRoot: Path, dicChosen: words.Choices, objTask: Task) -> None:
        """Reads what was fetched before."""
        self._objGame, self._pthRoot, self._dicChosen, self._objTask = objGame, pthRoot, dicChosen, objTask
        varNotes = files.read_json(pthRoot / NOTES)
        self._dicHad: dict[str, str] = varNotes if isinstance(varNotes, dict) else {}
        self._blnNew = False

    def run(self) -> bool:
        """Does every step that is meant for this system. Says if something new came."""
        self._pthRoot.mkdir(parents=True, exist_ok=True)
        try:
            if self._objGame.strId == "minecraft-java":
                self._minecraft()
            else:
                for objStep in self._objGame.steps:
                    self._objTask.check()
                    if objStep.here and self._wanted(objStep):
                        self._step(objStep)
            files.write_json(self._pthRoot / NOTES, self._dicHad)
            self._may_run(self._objGame.program)
        except DownloadError as excError:
            raise FetchError(str(excError)) from excError
        except (OSError, zipfile.BadZipFile, tarfile.TarError, LookupError, TypeError, ValueError) as excError:
            raise FetchError(f"{self._objGame.strName} could not be fetched: {excError}") from excError
        finally:
            shutil.rmtree(self._pthRoot / _OPENED, ignore_errors=True)
            with contextlib.suppress(OSError):
                (self._pthRoot / _PART).unlink(missing_ok=True)
        return self._blnNew

    def _fill(self, strText: str) -> str:
        """Puts the choices into a text."""
        return words.fill(strText, self._objGame, Path(), self._dicChosen)

    def _wanted(self, objStep: Step) -> bool:
        """Says if what somebody chose asks for a step."""
        if objStep.tupIf is None:
            return True
        return self._fill(f"{{{{{objStep.tupIf[0]}}}}}").casefold() == objStep.tupIf[1].casefold()

    def _may_run(self, strProgram: str) -> None:
        """Lets Linux and Mac start a program."""
        pthProgram = self._pthRoot / strProgram
        if not WINDOWS and strProgram and pthProgram.is_file():
            pthProgram.chmod(pthProgram.stat().st_mode | 0o111)

    def _ours(self) -> set[Path]:
        """The files with settings that are there. They stay as they are."""
        setOurs = set()
        for objSheet in self._objGame.sheets:
            pthFile = sheets.place(self._objGame, objSheet, self._pthRoot, self._dicChosen)
            if pthFile is not None and pthFile.is_file():
                setOurs.add(pthFile.resolve())
        return setOurs

    def _step(self, objStep: Step) -> None:
        """One step."""
        objStep = replace(
            objStep,
            strFrom=self._fill(objStep.strFrom) if objStep.strDo != "file" else objStep.strFrom,
            strTo=self._fill(objStep.strTo),
            strWhat=self._fill(objStep.strWhat),
            strVersion=self._fill(objStep.strVersion),
        )
        pthTo = _inside(self._pthRoot, objStep.strTo)
        match objStep.strDo:
            case "dir":
                pthTo.mkdir(parents=True, exist_ok=True)
            case "file" | "copy":
                blnCopy = objStep.strDo == "copy"
                pthFrom = _inside(self._pthRoot, objStep.strFrom) if blnCopy else pthTo
                if (blnCopy and not pthFrom.is_file()) or (pthTo.is_file() and (objStep.blnKeep or pthTo in self._ours())):
                    return
                pthTo.parent.mkdir(parents=True, exist_ok=True)
                if blnCopy:
                    shutil.copyfile(pthFrom, pthTo)
                else:
                    pthTo.write_text(objStep.strFrom, "utf-8")
            case "run":
                self._may_run(objStep.strTo)
            case "open":
                pthFrom = _inside(self._pthRoot, objStep.strFrom)
                if not pthFrom.is_file():
                    raise FetchError(f"The server of {self._objGame.strName} did not arrive complete. Try again.")
                self._open(pthFrom, pthTo, objStep)
                pthFrom.unlink()
            case "java":
                self._java(objStep.strVersion)
            case "net":
                self._net(objStep.strVersion)
            case _:
                self._one(objStep, pthTo)

    def _load(self, strUrl: str, strName: str, strSha256: str = "") -> Path:
        """Downloads one file beside the game."""
        self._objTask.update(f"Downloading {strName}")
        return download(
            strUrl, self._pthRoot / _PART, self._objTask, strSha256=strSha256, intLimit=_LARGEST, strName=strName
        )

    def _one(self, objStep: Step, pthTo: Path) -> None:
        """One file into its place, or what is in it, unless it is the same as the last time."""
        strUrl, strName = _address(objStep)
        if not strUrl:
            strHost = urlsplit(objStep.strFrom).hostname or "github.com"
            raise FetchError(f"{self._objGame.strName} was not found at {strHost}. Try again later.")
        strFinal, dicAbout = peek(strUrl)
        dicAbout = {strKey.casefold(): strIs for strKey, strIs in dicAbout.items()}
        strMark = dicAbout.get("etag") or dicAbout.get("last-modified", "")
        strSeen = f"{strUrl} {strMark} {dicAbout.get('content-length', '')}"
        strKey = f"{objStep.strDo} {objStep.strFrom} {objStep.strWhat}"
        if self._dicHad.get(strKey) == strSeen:
            return
        mchName = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', dicAbout.get("content-disposition", ""), re.IGNORECASE)
        strTold = unquote(mchName[1]) if mchName else ""
        strName = objStep.strName or strTold or strName or unquote(urlsplit(strFinal).path).rpartition("/")[2]
        strName = re.sub(r"[^A-Za-z0-9._ -]", "", strName.replace("\\", "/").rpartition("/")[2]).strip(". ") or "download"
        pthPart = self._load(strUrl, strName)
        if objStep.blnOpen:
            self._open(pthPart, pthTo, objStep)
        else:
            pthTo.mkdir(parents=True, exist_ok=True)
            files.replace_with_retry(pthPart, pthTo / strName)
        self._dicHad[strKey] = strSeen
        self._blnNew = True

    def _open(self, pthPacked: Path, pthTo: Path, objStep: Step) -> None:
        """Opens an archive beside the game, and moves it in. What the server made itself stays."""
        self._objTask.update("Unpacking", blnCanCancel=True)
        pthWork = self._pthRoot / _OPENED
        shutil.rmtree(pthWork, ignore_errors=True)
        pthWork.mkdir()
        _unpack(pthPacked, pthWork)
        pthFrom = pthWork
        for strPart in objStep.strSub.split("/") if objStep.strSub else ():
            lstFits = [
                pthOne for pthOne in sorted(pthFrom.iterdir()) if pthOne.is_dir() and fnmatch.fnmatch(pthOne.name, strPart)
            ]
            if not lstFits:
                raise FetchError(f"The server of {self._objGame.strName} did not arrive complete. Try again.")
            pthFrom = lstFits[0]
        if objStep.blnUp and len(lstAll := list(pthFrom.iterdir())) == 1 and lstAll[0].is_dir():
            pthFrom = lstAll[0]
        strWorld = self._objGame.text("world")
        pthWorld = self._pthRoot / strWorld if strWorld not in ("", ".") else None
        blnWorld = pthWorld is not None and pthWorld.is_dir() and any(pthWorld.iterdir())
        setOurs = self._ours()
        pthTo.mkdir(parents=True, exist_ok=True)
        for pthOne in sorted(pthFrom.rglob("*")):
            pthNew = pthTo / pthOne.relative_to(pthFrom)
            if pthOne.is_dir() and not pthOne.is_symlink():
                pthNew.mkdir(parents=True, exist_ok=True)
                continue
            blnTheirs = _LISTS.fullmatch(pthOne.name) or (
                blnWorld and pthWorld is not None and pthNew.is_relative_to(pthWorld)
            )
            if pthNew.exists() and (pthNew.resolve() in setOurs or blnTheirs):
                continue
            pthNew.parent.mkdir(parents=True, exist_ok=True)
            files.replace_with_retry(pthOne, pthNew)

    # What some servers need

    def _whole(self, strKey: str, strVersion: str, strUrl: str, strName: str, *, blnOneDeep: bool) -> None:
        """A program of its own into a folder of the server, when that version is not there yet."""
        pthInto = self._pthRoot / strKey
        if self._dicHad.get(strKey) == strVersion and pthInto.is_dir():
            return
        pthPart = self._load(strUrl, strName)
        pthWork = self._pthRoot / _OPENED
        shutil.rmtree(pthWork, ignore_errors=True)
        pthWork.mkdir()
        _unpack(pthPart, pthWork)
        lstAll = list(pthWork.iterdir())
        pthFrom = lstAll[0] if blnOneDeep and len(lstAll) == 1 else pthWork
        if MAC and (pthFrom / "Contents" / "Home").is_dir():
            pthFrom = pthFrom / "Contents" / "Home"
        if pthInto.is_dir():
            files.remove_tree(pthInto)
        files.replace_with_retry(pthFrom, pthInto)
        self._dicHad[strKey] = strVersion
        self._blnNew = True

    def _java(self, strVersion: str) -> None:
        """Java from Eclipse Temurin, into the folder "java" of the server."""
        strVersion = mchIs[0] if (mchIs := re.search(r"\d+", strVersion)) else "21"
        strSystem = "windows" if WINDOWS else "mac" if MAC else "linux"
        strArch = "aarch64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
        strUrl = (
            f"https://api.adoptium.net/v3/binary/latest/{strVersion}/ga/{strSystem}/{strArch}/jre/hotspot/normal/eclipse"
        )
        self._whole("java", strVersion, strUrl, f"Java {strVersion}", blnOneDeep=True)
        self._may_run("java/bin/java")

    def _net(self, strVersion: str) -> None:
        """Microsoft's .NET, into the folder "dotnet" of the server."""
        strVersion = strVersion if re.fullmatch(r"\d+\.\d+", strVersion) else "8.0"
        strSystem = {"win": "win", "mac": "osx"}.get(SYSTEM, "linux")
        strArch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
        strEnd = ".zip" if WINDOWS else ".tar.gz"
        strUrl = f"https://aka.ms/dotnet/{strVersion}/aspnetcore-runtime-{strSystem}-{strArch}{strEnd}"
        self._whole("dotnet", strVersion, strUrl, f".NET {strVersion}", blnOneDeep=False)
        self._may_run("dotnet/dotnet")

    # Minecraft: Java Edition

    def _minecraft(self) -> None:
        """The server of the chosen version from Mojang, Paper or Fabric, and the Java it needs."""
        strJar = self._dicChosen.get("Jar") or "server.jar"
        if strJar != "server.jar":
            # It brings its own program, as Forge and the mod packs do. Only its Java is looked after.
            self._java(java_of(self._pthRoot / strJar))
            return
        dicAll = fetch_json(_MOJANG)
        strVersion, strMaker = self._dicChosen.get("Version", "").strip(), self._dicChosen.get("Maker") or "vanilla"
        if strVersion in ("", "latest"):
            strVersion = dicAll["latest"]["release"]
        strAbout = next((dicOne["url"] for dicOne in dicAll["versions"] if dicOne["id"] == strVersion), "")
        if not strAbout:
            raise FetchError(f"There is no Minecraft {strVersion}.")
        dicAbout, strSum, strHow = fetch_json(strAbout), "", "sha256"
        strSafe = quote(strVersion, safe="")
        if strMaker == "paper":
            dicBuild = fetch_json(f"https://fill.papermc.io/v3/projects/paper/versions/{strSafe}/builds/latest")
            dicFile = (dicBuild.get("downloads") or {}).get("server:default") or {}
            strUrl, strSum = str(dicFile.get("url") or ""), str((dicFile.get("checksums") or {}).get("sha256") or "")
        elif strMaker == "fabric":
            strBase = "https://meta.fabricmc.net/v2/versions"
            lstLoaders = [dicOne["loader"] for dicOne in fetch_json(f"{strBase}/loader/{strSafe}")]
            strLoader = next((dicOne["version"] for dicOne in lstLoaders if dicOne.get("stable")), "")
            strSetup = next((dicOne["version"] for dicOne in fetch_json(f"{strBase}/installer") if dicOne.get("stable")), "")
            strUrl = f"{strBase}/loader/{strSafe}/{strLoader}/{strSetup}/server/jar" if strLoader and strSetup else ""
        else:
            dicFile = (dicAbout.get("downloads") or {}).get("server") or {}
            # Its maker offers no better sum.
            strUrl, strSum, strHow = str(dicFile.get("url") or ""), str(dicFile.get("sha1") or ""), "sha1"
        if not strUrl.startswith("https://"):
            raise FetchError(f"There is no server for Minecraft {strVersion} there yet.")
        self._java(str((dicAbout.get("javaVersion") or {}).get("majorVersion") or 8))
        strNow, pthJar = f"{strMaker} {strVersion} {strUrl} {strSum}", self._pthRoot / "server.jar"
        if self._dicHad.get("minecraft") == strNow and pthJar.is_file():
            return
        pthPart = self._load(strUrl, f"Minecraft {strVersion}")
        if strSum:
            with pthPart.open("rb") as filPart:
                if hashlib.file_digest(filPart, strHow).hexdigest() != strSum.lower():
                    raise FetchError("The download does not match its published checksum, so it was deleted.")
        files.replace_with_retry(pthPart, pthJar)
        self._dicHad["minecraft"] = strNow
        self._blnNew = True


def java_of(pthJar: Path) -> str:
    """The Java a server of Minecraft wants, as it stands in its program."""
    with (
        contextlib.suppress(OSError, zipfile.BadZipFile, KeyError, ValueError, TypeError),
        zipfile.ZipFile(pthJar) as filZip,
    ):
        intIs = int(json.loads(filZip.read("version.json"))["java_version"])
        if 7 < intIs < 100:
            return str(intIs)
    return "21"


def agreed(pthRoot: Path) -> bool:
    """Says if somebody agreed to the rules of Minecraft here."""
    with contextlib.suppress(OSError):
        return (
            re.search(r"^\s*eula\s*=\s*true\s*$", (pthRoot / "eula.txt").read_text("utf-8", "replace"), re.M | re.I)
            is not None
        )
    return False


def agree(pthRoot: Path) -> None:
    """Writes down that the person agreed, after the link to the rules."""
    (pthRoot / "eula.txt").write_text("# Agreed to in xKiller Outpost: https://aka.ms/MinecraftEULA\neula=true\n", "utf-8")
