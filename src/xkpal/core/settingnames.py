"""What each of the app's own settings is called on its page, for the event log.

The names are the very texts of the pages, so they are translated already. A setting that is missing here is still
written down, under the name it has in the file. A test makes sure that every name here belongs to a real setting.
"""

from __future__ import annotations

from .language import NAMES as LANGUAGES
from .skin import SCENES

# Where a setting is found, by the beginning of its path. The longest beginning counts.
AREAS = {
    "server": "Server setup",
    "server.launch": "Server setup",
    "restart": "Scheduled restarts",
    "timetable": "Timetable",
    "crash": "Restart after a crash",
    "backup": "Backups",
    "save_watch": "Automation",
    "memory": "Automation",
    "sleep": "Automation",
    "size": "Tune-up",
    "messages": "Automation",
    "guests": "Players",
    "rewards": "Players",
    "server_update": "Updates",
    "addon_update": "Updates",
    "piece_update": "Updates",
    "mod_store": "Mods",
    "transfers": "Downloads",
    "scanner": "Protection",
    "rules": "Protection",
    "watch": "Protection",
    "notifications": "Alerts",
    "notifications.discord": "Discord",
    "notifications.email": "Email",
    "notifications.ntfy": "ntfy",
    "notifications.pushover": "Pushover",
    "notifications.telegram": "Telegram",
    "notifications.slack": "Slack",
    "notifications.webhook": "Webhook",
    "bot": "Bots and commands",
    "telegram": "Bots and commands",
    "chat": "Bots and commands",
    "site": "Remote control",
    "websites": "Remote control",
    "games": "Other games",
    "home_name": "Server setup",
    "interface": "App settings",
}

NAMES = {
    "server.folder": "Folder",
    "server.steamcmd_folder": "SteamCMD folder",
    "server.start_with_app": "Start the server when this app opens",
    "server.stop_timeout": "Shutdown timeout",
    "server.launch.port": "Game port",
    "server.launch.community": "Show in the community server list",
    "server.launch.public_ip": "Public address",
    "server.launch.public_port": "Public port",
    "server.launch.performance_flags": "Multithreading options",
    "server.launch.worker_threads": "Worker threads",
    "server.launch.json_log": "JSON logs",
    "server.launch.show_console": "Show server window",
    "server.launch.priority": "Priority",
    "server.launch.cores": "Processor cores",
    "server.launch.extra": "Extra start options",
    "server.way.sandbox": "Sandbox",
    "server.way.wine": "Wine version",
    "server.way.image": "Image",
    "server.address": "Address",
    "server.group": "Group",
    "server.way.way": "How it runs",
    "server.way.url": "Address",
    "server.way.tool": "Program",
    "restart.mode": "Restart",
    "restart.every_hours": "Restart every",
    "restart.times": "Times",
    "restart.days": "Days",
    "restart.warn_minutes": "Warn players",
    "restart.wait_until_empty": "Wait until nobody is playing",
    "timetable.plans": "Entries",
    "crash.max_restarts": "Give up after",
    "crash.window_minutes": "Within",
    "crash.restart_after_clean_exit": "Also restart after a normal close",
    "crash.frozen_minutes": "Restart when it stops answering for",
    "backup.folder": "Folder",
    "backup.copy_to": "Second copy",
    "backup.away": "Copy on the internet",
    "backup.away_address": "Address",
    "backup.away_user": "Name",
    "backup.away_keep": "How many there",
    "backup.every_minutes": "Back up every",
    "backup.keep": "Keep",
    "backup.keep_count": "How many",
    "backup.keep_days": "Delete after",
    "backup.before_restart": "Back up before every restart",
    "backup.only_when_running": "Only while the server is running",
    "backup.only_when_played": "Only after somebody played",
    "save_watch.minutes": "Tell me after",
    "save_watch.restart": "Restart the server too",
    "memory.limit_gb": "Limit",
    "memory.minutes": "Only after it stays above for",
    "memory.warn_minutes": "Warn players",
    "sleep.minutes": "Close when empty for",
    "sleep.wake_on_join": "Wake when someone joins",
    "size.people": "Peak players",
    "size.plays_here": "I play on this computer too",
    "size.servers": "Servers on this computer",
    "messages.welcome": "Welcome",
    "messages.every_minutes": "One message every",
    "messages.lines": "Message",
    "messages.milestones": "Milestones",
    "messages.command_minutes": "Run every",
    "messages.commands": "Command",
    "guests.message": "Message",
    "guests.allowed": "Who may join",
    "server_update.check_hours": "Check every",
    "server_update.install": "Install automatically",
    "server_update.warn_minutes": "Warn players",
    "server_update.guard_too": "Update PalDefender too",
    "server_update.at_start": "Check before each start",
    "server_update.stay": "Stay on this version",
    "server_update.try_first": "Test first",
    "server_update.from_here": "Download once for every server here",
    "server_update.keep_versions": "Older versions to keep",
    "server_update.steam_account": "Steam account",
    "addon_update.install": "Install automatically",
    "piece_update.install": "Update packages automatically",
    "piece_update.python": "Python",
    "mod_store.sets": "Sets of mods",
    "mod_store.nexus": "Nexus Mods",
    "mod_store.thunder": "Thunderstore",
    "mod_store.look": "Check daily",
    "mod_store.install": "Install new versions while nobody is playing",
    "mod_store.try_first": "Test new versions first",
    "transfers.folder": "Folder",
    "transfers.at_once": "At the same time",
    "transfers.kb_per_second": "Speed limit",
    "scanner.defender": "Microsoft Defender",
    "scanner.other": "Another antivirus",
    "scanner.clam": "ClamAV",
    "scanner.look_up": "VirusTotal",
    "scanner.downloads": "Downloads, uploads and mods",
    "scanner.engines": "Quarantine after",
    "scanner.hold_unsure": "Quarantine unscanned files",
    "scanner.every_days": "Scan the server folder every",
    "scanner.redraw": "Redraw added pictures",
    "rules.names": "Part of a name",
    "rules.names_then": "Blocked names",
    "rules.words": "Word",
    "rules.words_then": "Blocked words",
    "rules.messages": "Allowed messages",
    "rules.seconds": "Within",
    "rules.messages_then": "Too many messages",
    "rules.values": "Impossible levels and speeds",
    "rules.top_level": "Highest level",
    "rules.top_speed": "Highest speed",
    "rules.values_then": "When somebody has them",
    "rules.per_address": "Players per connection",
    "rules.address_then": "When there are more",
    "rules.away_minutes": "Kick idle players after",
    "rules.away_full": "Only when the server is nearly full",
    "rules.warnings": "Warnings before a kick",
    "rules.ban_hours": "Ban length",
    "rules.spare_team": "Ignore my team",
    "watch.guesses": "Guessed passwords",
    "watch.wrong": "Tell me after",
    "watch.strangers": "Strangers at the control ports",
    "watch.floods": "Floods",
    "watch.programs": "Changed program files",
    "watch.started": "Programs the server starts",
    "watch.mods": "Mods that appear",
    "watch.settings": "Settings and bans",
    "watch.world": "The world",
    "watch.backups": "The backups",
    "watch.app": "This app itself",
    "watch.places": "Sign-ins from new places",
    "watch.known": "Addresses of your admins",
    "watch.links": "Floods",
    "notifications.discord.name": "Name shown in Discord",
    "notifications.email.host": "Mail server",
    "notifications.email.port": "Port",
    "notifications.email.security": "Security",
    "notifications.email.username": "User name",
    "notifications.email.sender": "Sender",
    "notifications.ntfy.server": "Server",
    "notifications.pushover.device": "Device",
    "notifications.pushover.loud": "Problems break through quiet hours",
    "notifications.telegram.chat": "Chat",
    "bot.server_id": "Discord server ID",
    "bot.anyone_can_view": "Anyone can check on the server",
    "bot.chat_channel": "Channel for the game's chat",
    "bot.chat_back": "Also from Discord into the game",
    "chat.mark": "Command prefix",
    "chat.anyone_can_view": "Anyone can ask how the server is doing",
    "chat.check_twice": "Confirm risky commands",
    "brand.name": "Name",
    "brand.website": "Website",
    "brand.discord": "Discord",
    "brand.help": "Help",
    "brand.loading": "Text while it loads",
    "brand.panel": "On the control panel",
    "site.port": "Port",
    "site.reach": "Open for",
    "site.website": "Website for visitors",
    "site.secure": "Encryption",
    "site.title": "Name",
    "site.welcome": "Sign-in message",
    "site.accent": "Accent color",
    "site.theme_file": "Theme",
    "site.picture": "Picture",
    "site.public": "Public status",
    "site.stay_days": "Sign out after",
    "site.idle_hours": "Sign out when unused for",
    "site.two_step": "Two-step sign-in",
    "site.company_on": "Company sign-in",
    "site.company": "Address of the company sign-in",
    "site.company_id": "Client ID",
    "site.company_name": "Name on the button",
    "site.company_role": "New people",
    "site.company_domains": "Email addresses ending in",
    "site.shield": "Protection",
    "site.tries": "Failed sign-ins",
    "site.block_minutes": "Block for",
    "site.per_minute": "Requests per minute",
    "site.traps": "Bot traps",
    "site.only_countries": "Allow only these countries",
    "site.folder": "Folder",
    "site.look": "View files",
    "site.upload": "Upload files",
    "site.remove": "Delete files",
    "site.file_mb": "Largest file",
    "site.programs": "Allow programs",
    "site.bin_days": "Empty bin after",
    "site.managers": "Other managers",
    "site.recalls": "Bring back one player",
    "site.second": "Two people for dangerous things",
    "site.certificate": "Your own certificate",
    "site.countries": "Countries",
    "site.only": "Allowed addresses",
    "site.refused": "Blocked addresses",
    "interface.language": "Language",
    "interface.told": "Language of messages",
    "interface.theme": "Theme",
    "interface.theme_file": "Colors",
    "interface.accent": "Accent color",
    "interface.landscape": "Background",
    "interface.look": "Look",
    "interface.colors": "Your colors",
    "interface.pages": "Order of the pages",
    "interface.pages_away": "Hidden pages",
    "interface.page_names": "Names of the pages",
    "interface.cards": "Order of the cards",
    "interface.cards_away": "Hidden cards",
    "interface.touch": "Touch controls",
    "interface.scale": "Size",
    "interface.close_to_tray": "Keep running in the background",
    "interface.start_minimized": "Start minimized",
    "interface.start_screen": "Start screen",
    "interface.as_administrator": "Run as administrator",
    "interface.start_with_windows": "Open at sign-in",
    "interface.picture": "Picture",
    "interface.partners": "Show partner offers",
    "interface.map_picture": "Map",
    "interface.greetings": "Greetings",
    "websites.web_server": "Web server",
    "websites.way": "Address on the internet",
    "websites.database_port": "Port of the database",
    "websites.database_mb": "Memory for the database",
    "websites.sites": "Websites",
    "games.servers": "Servers",
}

_THEN = {"tell": "Only tell me", "warn": "Warn the player", "kick": "Kick", "ban": "Ban for a while"}
# What the choices of a list are called on the page.
CHOICES = {
    "backup.keep": {"spread": "Fewer as they get older", "count": "Newest only"},
    "restart.mode": {"daily": "At set times", "interval": "Every few hours"},
    "server.launch.priority": {"normal": "Normal", "above": "Above normal", "high": "High"},
    "rules.names_then": _THEN,
    "rules.words_then": _THEN,
    "rules.messages_then": _THEN,
    "rules.values_then": _THEN,
    "rules.address_then": _THEN,
    "site.reach": {"here": "Only this computer", "home": "This network", "everywhere": "Everyone on the internet"},
    "site.two_step": {"offered": "Optional", "needed": "Required"},
    "interface.language": {"auto": "Automatic", **LANGUAGES},
    "interface.theme": {"auto": "Automatic", "dark": "Dark", "light": "Light"},
    "websites.web_server": {"caddy": "Caddy", "nginx": "nginx", "apache": "Apache"},
    "websites.way": {"": "None", "direct": "Your domain", "tunnel": "Your domain through Cloudflare"},
    "interface.touch": {"auto": "Automatic", "on": "Always", "off": "Never"},
    "interface.landscape": {**SCENES, "own": "Your own", "theme": "From the theme"},
}


def area_of(strPath: str) -> str:
    """The page or the service a setting belongs to. Empty when there is no name for it."""
    lstParts = strPath.split(".")
    lstBeginnings = (".".join(lstParts[:intCount]) for intCount in range(len(lstParts) - 1, 0, -1))
    return next((AREAS[strStart] for strStart in lstBeginnings if strStart in AREAS), "")


def name_of(strPath: str) -> str:
    """A setting the way its page calls it, with the page before it."""
    strArea = area_of(strPath)
    if strPath.endswith(".enabled") and strArea:
        return f"Alerts: {strArea}"  # Only a way to be told about something has a switch of its own.
    strName = NAMES.get(strPath) or "Setting " + strPath.rpartition(".")[2].replace("_", " ")
    return f"{strArea}: {strName}" if strArea else strName


def _plan(varItem: object) -> str:
    """One entry of the timetable, as the page shows it."""
    # Only here, because the settings themselves need this file.
    from . import schedule
    from .files import from_row
    from .settings import PlanSettings

    try:
        objPlan = varItem if isinstance(varItem, PlanSettings) else from_row(PlanSettings, varItem)
        strWords = f"{schedule.title_of(objPlan)}, {schedule.plan_words(objPlan)}"
    except (TypeError, ValueError, KeyError):
        return str(varItem)
    return strWords if objPlan.blnOn else f"{strWords} (off)"


def value_of(strPath: str, varValue: object) -> str:
    """One saved value the way its page says it."""
    if isinstance(varValue, bool) or varValue is None:
        return "On" if varValue else "Off"
    if strPath == "timetable.plans" and isinstance(varValue, list):
        return "; ".join(_plan(varItem) for varItem in varValue) or "Nothing"
    if strPath in ("websites.sites", "games.servers") and isinstance(varValue, list):
        # Only the names. The rest of each is on its page.
        lstNames = [str(varOne.get("name", "")) if isinstance(varOne, dict) else varOne.strName for varOne in varValue]
        return ", ".join(filter(None, lstNames)) or "Nothing"
    if isinstance(varValue, list):
        return ", ".join(str(varItem) for varItem in varValue) or "Nothing"
    return CHOICES.get(strPath, {}).get(str(varValue), str(varValue)) or "Nothing"
