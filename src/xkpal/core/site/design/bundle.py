"""The whole website in one file, to keep it or to take it to another server."""

from __future__ import annotations

import contextlib
import json
import zipfile
from pathlib import Path
from typing import Any

from ...airlock import AirlockError, gate, parcels
from ...files import open_zip
from ..folder import check_room
from ..people import SiteError
from . import check
from .kept import Kept

NAME = "website.json"
FOLDER = "media/"
MOST_WORDS = 20 * 1024 * 1024
LIMITS = parcels.Limits(1000, 2 * 1024**3)


def _known(strName: str) -> bool:
    """Says if a file belongs to a website: its design, or something that was uploaded."""
    return strName == NAME or (strName.startswith(FOLDER) and check.media(strName.removeprefix(FOLDER)))


def pack(objKept: Kept, pthFile: Path) -> Path:
    """Writes the draft and every file it uses."""
    dicDesign, dicNames = objKept.draft()["design"], objKept.names()
    dicUsed = {strId: dicNames[strId] for strId in sorted(check.used_media(dicDesign)) if strId in dicNames}
    pthFile.parent.mkdir(parents=True, exist_ok=True)
    # Only the newest one stays, and only until the app closes.
    for pthOld in pthFile.parent.glob("website-*.zip"):
        with contextlib.suppress(OSError):
            pthOld.unlink()
    check_room(pthFile.parent, sum((objKept.pthMedia / strId).stat().st_size for strId in dicUsed))
    # Pictures and videos are packed already, so packing them again would only take time.
    with zipfile.ZipFile(pthFile, "w", zipfile.ZIP_STORED) as filAll:
        filAll.writestr(NAME, json.dumps({"design": dicDesign, "files": dicUsed}, ensure_ascii=False, indent=1))
        for strId in dicUsed:
            filAll.write(objKept.pthMedia / strId, FOLDER + strId)
    return pthFile


def unpack(objKept: Kept, pthFile: Path, pthWork: Path) -> dict[str, Any]:
    """Takes in the files of a packed website, and gives its design with the names the files have here."""
    pthPart = pthWork / f"{pthFile.stem}-part"
    try:
        with open_zip(pthFile) as filAll:
            dicInside = parcels.contents(filAll, LIMITS, _known)
            if NAME not in dicInside or dicInside[NAME].file_size >= MOST_WORDS:
                raise SiteError("This is not a website from this app.")
            check_room(pthWork, sum(objOne.file_size for objOne in dicInside.values()))
            varAll = gate.words(filAll.read(NAME), MOST_WORDS)
            strDesign = json.dumps(varAll["design"])
            for strId, dicOne in varAll.get("files", {}).items():
                # Only names this app gives are looked for, so a file can never land anywhere else.
                if not check.media(strId) or FOLDER + strId not in dicInside or strId not in strDesign:
                    continue
                pthPart.unlink(missing_ok=True)
                parcels.take_out(filAll, dicInside[FOLDER + strId], pthPart)
                dicTaken = objKept.take(pthPart, str(dicOne.get("name", strId)), blnAny=True)
                strDesign = strDesign.replace(strId, dicTaken["id"])
            return check.design(json.loads(strDesign))
    except (zipfile.BadZipFile, KeyError, TypeError, AttributeError, ValueError, RuntimeError) as excError:
        if isinstance(excError, (SiteError, AirlockError)):
            raise
        raise SiteError("This is not a website from this app.") from excError
    finally:
        pthPart.unlink(missing_ok=True)
