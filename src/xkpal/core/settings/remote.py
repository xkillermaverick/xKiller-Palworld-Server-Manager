"""Settings of the websites the server is controlled from."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class BadgeSettings:
    """A badge that somebody earned on the website. Its words come from there, so a new one needs no update of the app."""

    strId: str = ""
    strSign: str = ""
    # In English, Spanish and Japanese.
    lstName: list[str] = field(default_factory=list)
    lstHow: list[str] = field(default_factory=list)


@dataclass(slots=True)
class StandingSettings:
    """What the website said last about a sign-in or a product key, for the times when it cannot be reached."""

    strAccount: str = ""
    blnActive: bool = False
    intOfflineDays: int = 0
    strWarning: str = ""
    dblAnswered: float = 0.0
    # A commercial license, and the moment it ends. 0 means never.
    blnCommercial: bool = False
    dblUntil: float = 0.0
    # It is a key that says everything itself, from the file all servers on this computer share.
    blnSigned: bool = False
    # Why the account may not do anything right now, in the website's words.
    strRefused: str = ""
    # Who it is there: the rank and its number from 1 to 4, a member since when, the number of the picture, the badges.
    strRank: str = ""
    intLevel: int = 0
    dblSince: float = 0.0
    intFace: int = 0
    lstBadges: list[BadgeSettings] = field(default_factory=list)
    # The website's own words and their signature. When the app starts, it reads all of the above from them again, so
    # writing something else in this file changes nothing.
    lstProof: list[str] = field(default_factory=list)


@dataclass(slots=True)
class DisabledSettings:
    """A part the website disabled, and for which versions."""

    strName: str = ""
    # From this version of Palworld on, and up to this version of the app. Empty means every one.
    strPalworld: str = ""
    strApp: str = ""


@dataclass(slots=True)
class RemoteSettings:
    """The website. The tokens themselves are in the computer's password store, never here."""

    # Offline mode: nothing is sent to the website and nothing is asked there.
    blnOffline: bool = False
    strMachine: str = ""
    objAccount: StandingSettings = field(default_factory=StandingSettings)
    objKey: StandingSettings = field(default_factory=StandingSettings)
    # The account that the person at this computer allowed to control the app.
    strAllowed: str = ""
    # The website said that it can control this app.
    blnWebsiteCan: bool = False
    intWarnMinutes: int = 1
    # The orders the person at this computer does not take from the website.
    lstRefused: list[str] = field(default_factory=list)
    strEnded: str = ""
    # The website's owner wants installs to activate themselves. Until he does, no ID of anything is sent.
    blnActivation: bool = False
    # What the website lets everybody use before the app is activated.
    dicFree: dict[str, bool] = field(default_factory=dict)
    # Parts that are disabled for everybody at the moment, and the website's words about parts that changed.
    lstDisabled: list[DisabledSettings] = field(default_factory=list)
    dicWhy: dict[str, str] = field(default_factory=dict)
    # Parts that moved to the commercial license, as long as nobody here has closed that message.
    lstMoved: list[str] = field(default_factory=list)
    # When the website said so for the last time, to a day. A part does not stay disabled when it is silent for too long.
    dblHeard: float = 0.0
    # The website looks hacked: why, when the app looks at it again, and the signed words that prove it.
    strHacked: str = ""
    dblLookAgain: float = 0.0
    lstHackProof: list[str] = field(default_factory=list)
    # The signed words all of these come from. They are read again when the app starts.
    lstSwitches: list[str] = field(default_factory=list)


@dataclass(slots=True)
class HomeNameSettings:
    """A name that always leads to this connection. Its password is with the other secrets."""

    strService: str = ""
    strName: str = ""
    strUser: str = ""
    # Where to tell it, only for a service that is not in the list.
    strServer: str = ""


@dataclass(slots=True)
class BrandSettings:
    """The name and the links on the control panel. The logo is a file beside the settings."""

    strName: str = ""
    strWebsite: str = ""
    strDiscord: str = ""
    strHelp: str = ""
    # What stands below the logo while the app and the websites load. Only with a commercial license.
    strLoading: str = ""
    # Shown on the control panel. Anybody may have that.
    blnPanel: bool = False


@dataclass(slots=True)
class SiteSettings:
    """The app's own website, for a browser or a phone. The accounts are in a file of their own."""

    intPort: int = 8480
    # Who can reach it: this computer ("here"), this network ("home") or anybody with the address ("everywhere").
    strReach: str = "home"
    blnSecure: bool = True
    # The website for visitors. Without it, the address leads to the control panel.
    blnWebsite: bool = True
    # A certificate of your own. Without one the app makes one, and the browser asks once.
    strCertificate: str = ""
    strCertificateKey: str = ""
    # Names the site is reached under, such as palworld.example.com, and programs that pass visitors on to it.
    lstNames: list[str] = field(default_factory=list)
    lstProxies: list[str] = field(default_factory=list)
    # The address on the internet that the app looks after: none, one from Cloudflare that changes ("quick"), a name of
    # your own through Cloudflare ("tunnel"), a name of your own that leads straight here ("direct"), or one that comes
    # through a web server of your own ("own"), which has this port in its settings.
    strDoor: str = ""
    strDoorName: str = ""
    intOwnPort: int = 8481
    # The web server for a name that leads straight here.
    strWebServer: str = "caddy"
    # What it looks like. Empty means the same as the app.
    strTitle: str = ""
    strWelcome: str = ""
    strAccent: str = ""
    # A theme file for the site alone. "none" means the standard colors, whatever the app uses.
    strThemeFile: str = ""
    strPicture: str = ""
    # Pages nobody gets to see, whatever they may do.
    lstHidden: list[str] = field(default_factory=list)
    # Shows if the server is up and how many people play, without signing in.
    blnPublic: bool = False
    intStayDays: int = 14
    intIdleHours: int = 48
    strTwoStep: str = "offered"
    # The sign-in of a company that speaks OpenID Connect: its address, what this app is called there, what stands on the
    # button, and what somebody gets who has no account here yet. The secret is kept with the other passwords.
    blnCompanyOn: bool = False
    strCompany: str = ""
    strCompanyId: str = ""
    strCompanyName: str = ""
    strCompanyRole: str = ""
    lstCompanyDomains: list[str] = field(default_factory=list)
    # Protection against attackers.
    blnShield: bool = True
    intTries: int = 5
    intBlockMinutes: int = 15
    intPerMinute: int = 300
    blnTraps: bool = True
    lstOnly: list[str] = field(default_factory=list)
    lstRefused: list[str] = field(default_factory=list)
    # Two letters for each country. They come from the program that passes visitors on, such as Cloudflare.
    lstCountries: list[str] = field(default_factory=list)
    blnOnlyCountries: bool = False
    # The one folder whose files can be reached. Without a folder, or with all three off, there are no files at all.
    strFolder: str = ""
    blnLook: bool = False
    blnUpload: bool = False
    blnRemove: bool = False
    intFileMb: int = 512
    blnPrograms: bool = False
    intBinDays: int = 30
    # Managers on other computers may link themselves, each with a role. They need no account.
    blnManagers: bool = False
    # How often a week somebody who may restore backups, and has no save editor, may bring back one player. And when it was.
    intRecalls: int = 3
    lstRecalled: list[float] = field(default_factory=list)
    # Dangerous things wait until a second person agrees.
    blnSecond: bool = False

    @property
    def public(self) -> bool:
        """Says if everybody on the internet can reach it."""
        return self.strReach == "everywhere" or bool(self.strDoor)
