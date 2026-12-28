"""The older servers Steam still has, by the number it knows them under.

Steam gives every build of the server two numbers, one for Windows and one for Linux, and lists neither. These were
collected by others: the Linux ones by the palworld-server-docker project (MIT license), the Windows ones by SteamDB,
which knows on which day it first saw them. The versions 1.0.5 and 1.1.0 for Windows come from the Takaro connectors,
1.1.0 for Linux from the notes on breeding by czdtech, and 1.1.1 from Steam itself.

https://palworld-server-docker.loef.dev/guides/pinning-game-version
https://steamdb.info/depot/2394011/manifests/
https://github.com/czdtech/palworld-1-0-breeding-changes
"""

from __future__ import annotations

# The parts of Palworld's server on Steam.
WINDOWS_DEPOT, LINUX_DEPOT = 2394011, 2394012
LISTS = "https://steamdb.info/depot/{}/manifests/"

# Newest first.
LINUX = {
    "1.1.1": "2144810347239815758",
    "1.1.0": "3983503928244234837",
    "1.0.2.101103": "1480973772525600530",
    "1.0.2.100993": "6205737992414484907",
    "1.0.2": "1078324976643066553",
    "1.0.1": "2167164727892555341",
    "1.0.0": "3392720560779800260",
    "0.7.3": "5125159522749666228",
    "0.7.2": "7743228609268535996",
    "0.7.1": "2194336714352902668",
    "0.7.0": "425036885590395310",
    "0.6.9": "3893574637546538559",
    "0.6.8": "7543835373978771853",
    "0.6.7": "3995671553375425471",
    "0.6.6": "6415730362733705279",
    "0.6.5": "5432643748200410263",
    "0.6.4": "3612882697748699584",
    "0.6.2": "827371074969047862",
    "0.6.1": "7756643464666999838",
    "0.6.0": "3764729529995383980",
    "0.5.5": "7828355383304947",
    "0.5.4": "5539885758268531766",
    "0.5.3": "7732507078282743071",
    "0.5.2": "267999471071788047",
    "0.5.1": "6596731130030310701",
    "0.4.15.66880": "7437307725616060428",
    "0.4.15": "1367771460964183113",
    "0.4.14": "2423583208459052375",
    "0.4.13": "7797657007844256194",
    "0.4.12": "8740356471807192597",
    "0.3.12": "4799126612816973970",
    "0.3.11": "2179856120374736396",
    "0.3.10": "752220234171168889",
    "0.3.9": "7493245879597781625",
    "0.3.8": "8676441150170012909",
    "0.3.7": "2342038768084482228",
    "0.3.6": "7750307484972290423",
    "0.3.5": "6538676263384401448",
    "0.3.4": "2579525995905578621",
    "0.3.3": "8939748203712584968",
    "0.3.2": "7197559707261547198",
    "0.3.1": "4278745071359475598",
    "0.2.4.0": "3872500952532478729",
    "0.2.3.0": "5441332432956841998",
    "0.2.2.0": "3713294686782778004",
    "0.2.1.0": "8977386334474359538",
    "0.2.0.6": "1677469329840659324",
    "0.1.5.1": "2815085007637542021",
    "0.1.5.0": "3750364703337203431",
    "0.1.4.1": "6370735655629434989",
    "0.1.4.0": "4190579964382773830",
    "0.1.3.0": "1354752814336157338",
}
# Where only the day is known, the day is the name.
WINDOWS = {
    "1.1.1": "5639160186534591031",
    "1.1.0": "7577721935070555901",
    "1.0.5": "1836396121091905196",
    "from 7 September 2026": "1255909640202740384",
    "from 12 August 2026": "712581721594635112",
    "from 30 July 2026": "2329769030848955382",
    "from 15 July 2026": "959286178212427927",
    "from 10 July 2026": "4441848255153707890",
    "from 6 April 2026": "8881758583774386766",
    "from 16 February 2026": "3449596732872655100",
}


def depot(blnWindows: bool) -> int:
    """The number of the part that has the server for one system."""
    return WINDOWS_DEPOT if blnWindows else LINUX_DEPOT


def older(blnWindows: bool) -> dict[str, str]:
    """The names of the older servers for one system, newest first, with their numbers."""
    return WINDOWS if blnWindows else LINUX


def name_of(strManifest: str) -> str:
    """The name of the version with this number, or nothing."""
    return next(
        (strName for dicNames in (LINUX, WINDOWS) for strName, strKnown in dicNames.items() if strKnown == strManifest), ""
    )
