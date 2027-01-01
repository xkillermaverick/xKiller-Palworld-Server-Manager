"""Settings of the websites that run on this computer beside the control panel."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class WebsiteSettings:
    """One website. The password of its database is with the other secrets."""

    # Never changes, so its files and its password stay with it when it gets another name.
    strId: str = ""
    strName: str = ""
    strFolder: str = ""
    blnOn: bool = True
    intPort: int = 8600
    # Other devices in this network can open it under this computer's address and the port.
    blnHome: bool = False
    # The name visitors type, such as www.example.com. Empty means it has none.
    strAddress: str = ""
    # The PHP it runs with, under the name in core/hosting/backends.py. Empty means that no PHP runs.
    strPhp: str = ""
    # An address that is not there opens the first page. WordPress, Laravel and apps with one page want that.
    blnFirstPage: bool = False
    intUploadMb: int = 64
    intMemoryMb: int = 256
    intSeconds: int = 60
    intWorkers: int = 5
    # Protections somebody can turn off when a website needs it.
    blnStartsPrograms: bool = False
    blnPhpInUploads: bool = False
    # Only for WordPress. Somebody may write PHP in its pages for the owner, and old apps may sign in (XML-RPC).
    blnEditsCode: bool = True
    blnOldApps: bool = True
    # What the app updates in a WordPress: everything ("all"), only fixes of WordPress itself beside its plug-ins and
    # themes ("small"), or nothing.
    strKeepNew: str = "all"
    # The name of its database, and of the user who may use it. Empty means it has none.
    strDatabase: str = ""
    # A new WordPress that nobody has set up yet. Until then only this computer can open it.
    blnSetup: bool = False
    # Days between two backups. 0 means never.
    intCopyDays: int = 1


@dataclass(slots=True)
class WebsitesSettings:
    """What all of them share, and the list."""

    strWebServer: str = "caddy"
    # How the names get here: not at all, straight ("direct"), through Cloudflare ("tunnel") or a web server
    # of the user ("own").
    strWay: str = ""
    intDatabasePort: int = 3307
    intDatabaseMb: int = 128
    # A MySQL or MariaDB that was here before, and the account the app uses there. Its password is with the secrets.
    blnTheirs: bool = False
    intTheirPort: int = 3306
    strTheirUser: str = ""
    lstSites: list[WebsiteSettings] = field(default_factory=list)
