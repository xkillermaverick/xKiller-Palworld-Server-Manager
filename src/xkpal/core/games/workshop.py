"""Collections of Steam's Workshop: one number for many mods. Steam tells everybody what is in one, without a key."""

from __future__ import annotations

import json
import logging
import urllib.parse

from ..download import DownloadError, fetch_bytes

logApp = logging.getLogger(__name__)

_ASK = "https://api.steampowered.com/ISteamRemoteStorage/GetCollectionDetails/v1/"
_COLLECTION = 2
_MOST, _DEEP = 300, 3


def _inside(lstItems: list[str]) -> dict[str, list[tuple[str, bool]]]:
    """What is in those that are collections: each number, and if that is a collection again."""
    dicAsk = {"collectioncount": str(len(lstItems))}
    dicAsk |= {f"publishedfileids[{intAt}]": strItem for intAt, strItem in enumerate(lstItems)}
    dicHow = {"Content-Type": "application/x-www-form-urlencoded"}
    bytSaid = fetch_bytes(
        _ASK, intLimit=4 * 1024**2, dicHeaders=dicHow, dblTimeout=15, bytBody=urllib.parse.urlencode(dicAsk).encode()
    )
    return {
        str(dicOne["publishedfileid"]): [
            (str(dicItem["publishedfileid"]), dicItem.get("filetype") == _COLLECTION) for dicItem in dicOne["children"]
        ]
        for dicOne in json.loads(bytSaid)["response"]["collectiondetails"]
        if dicOne.get("children")
    }


def opened(lstItems: list[str]) -> list[str]:
    """The same numbers, with what is in each collection in its place. Without Steam they stay as they are."""
    lstAll = list(lstItems)
    setAsk = set(lstAll)
    try:
        for _intDeep in range(_DEEP):
            if not setAsk:
                break
            dicInside = _inside(sorted(setAsk)[:_MOST])
            lstAll = [
                strOne
                for strItem in lstAll
                for strOne in ([strIn for strIn, _blnMore in dicInside[strItem]] if strItem in dicInside else [strItem])
            ]
            setAsk = {strIn for lstIn in dicInside.values() for strIn, blnMore in lstIn if blnMore}
    except (DownloadError, ValueError, LookupError, TypeError, AttributeError) as excError:
        logApp.warning("Steam did not say what is in the collections: %s", excError)
    return list(dict.fromkeys(strOne for strOne in lstAll if strOne.isdecimal()))[:_MOST]
