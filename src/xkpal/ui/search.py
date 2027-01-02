"""The search box in the sidebar: pages, optional features and world settings."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from ..core import catalog, guardlist
from ..core.features import FEATURES
from ..core.language import shown

if TYPE_CHECKING:
    from .pages import Entry

# The page each feature is switched on from.
HOMES = {
    "guests": "players",
    "player_log": "players",
    "rewards": "players",
    "world_map": "map",
    "mods": "mods",
    "mod_store": "mods",
    "virus_scanner": "protection",
    "protection_watch": "protection",
    "player_rules": "protection",
    "notifications": "alerts",
    "discord_bot": "bot",
    "telegram_bot": "bot",
    "chat_commands": "bot",
    "assistant": "bot",
    "remote": "remote",
    "site": "remote",
    "websites": "remote",
    "home_name": "server",
    "servers": "servers",
    "games": "games",
    "brand": "servers",
    "app_updates": "updates",
    "server_updates": "updates",
    "addon_updates": "updates",
    "piece_updates": "updates",
}
# Words people use that are not on the page itself.
ALSO = {
    "automation": "schedule scheduler scheduled timer cron task time clock weekly daily event weekend auto restart update save",
    "backups": "restore import undo worlds folder copies disk drive usb palworld own",
    "worldtools": "move import convert converter xbox game pass steam save co-op coop transfer character host fix repair "
    "corrupt corrupted damaged broken level.sav json cross-save crossplay account link guid id worldoption player "
    "edit editor pal pals item items inventory passive skill level talent iv soul give palworldsavetools palstudio",
    "tuneup": "config configuration fixer repair settings file ini engine.ini tick rate ticks fps speed lag rubber banding "
    "60 120 performance threads priority cores optimize tweak",
    "world": "config configuration generator palworldsettings.ini paste copy file",
    "paldefender": "anti-cheat cheater hacker ban whitelist protection security",
    "protection": "attack attacker intruder ddos flood brute force password guessing open port firewall fingerprint tampered "
    "changed files rules bad words name filter spam speed hack cheater level idle afk kick antivirus anti-virus defender clamav virustotal malware trojan threat scan quarantine held back security",
    "mods": "nexus nexusmods thunderstore ue4ss palschema lua pak script browser download addon add-on plug-in workshop loader",
    "alerts": "pushover telegram slack email ntfy webhook gotify bark wecom dingtalk home assistant phone notification greetings holiday christmas message news",
    "bot": "ai assistant joyeuse chatgpt claude ollama discord telegram chat commands token permissions roles people rights in-game admin",
    "choices": "theme dark light color startup shortcut start menu desktop taskbar pin dock",
    "server": "port folder install update password firewall permissions chmod owner group root rights quarantine docker podman "
    "container wine proton sandbox bubblewrap amp cubecoders pelican pterodactyl linuxgsm systemd service panel steamcmd "
    "dynamic dns ddns dyndns domain name ip address noip duckdns dynu",
    "updates": "upgrade new version python packages steam build check visual c++ runtime redistributable directx missing dll",
    "distant": "permissions address remote computer rights quarantine amp cubecoders pelican pterodactyl panel",
    "remote": "sign in login account website activate activation pair code offline mode control panel browser phone "
    "web panel https certificate two-step company openid oidc sso google microsoft okta keycloak invite accounts plug-ins upload files block bots firewall",
    "servers": "more add another second multiple many link manager group fleet network customers rolling all at once shared bans copy",
    "games": "minecraft java bedrock paper fabric rust valheim ark terraria factorio satisfactory counter-strike garry's mod halo "
    "7 days to die project zomboid enshrouded conan dayz arma unturned another game amp instance",
    "transfers": "upload transfer queue speed limit bandwidth pause resume checksum sha256",
    "about": "licenses credits version coffee usage repair damaged changed files reinstall original agreement privacy",
    "console": "log command rcon event events history record who did what csv export",
}
# Tabs that people look for by other words than those on them.
INSIDE = {
    "remote:Address": "domain name own website internet https certificate let's encrypt web server caddy nginx apache cloudflare "
    "tunnel dns port forward 80 443",
    "about:Commercial license": "product key activate activation business customers rent hosting shop",
    "tuneup:This computer": "recommended recommend suggest hardware requirements ram memory cpu players how many people ssd disk "
    "size fit capacity strong weak",
    "updates:Palworld versions": "older old previous go back downgrade rollback revert pin stay manifest depot steam sign in",
}
MOST = 24


def find(
    lstWords: Sequence[str], lstPages: Sequence[Entry], *, blnWorld: bool, blnGuard: bool = False
) -> list[tuple[str, str, str, str, str]]:
    """Best matches first: names of pages, then features, then settings by name, then by explanation."""
    dicEntries = {objPage.strId: objPage for objPage in lstPages}

    def fits(strText: str) -> bool:
        """Says if every typed word is in the text, in English or in the language of the window."""
        strBoth = f"{strText}\n{shown(strText)}".lower()
        return all(strWord in strBoth for strWord in lstWords)

    dicFound: dict[str, tuple[str, str, str, str, str]] = {}

    def add(strTarget: str, strTitle: str, objPage: Entry, strNote: str) -> None:
        """Adds a page once, however often it matches."""
        dicFound.setdefault(strTarget, (strTarget, strTitle, objPage.strIcon, objPage.strShade, strNote))

    for objPage in lstPages:
        if fits(objPage.strTitle):
            add(objPage.strId, objPage.strTitle, objPage, "Page")
    for objFeature in FEATURES:
        objPage = dicEntries.get(HOMES.get(objFeature.strId, "automation"))
        if objPage is not None and fits(f"{objFeature.strTitle}\n{objFeature.strHelp}"):
            add(f"{objPage.strId}:{objFeature.strTitle}", objFeature.strTitle, objPage, objPage.strTitle)
    for objPage in lstPages:
        if fits(f"{objPage.strTitle}\n{ALSO.get(objPage.strId, '')}"):
            add(objPage.strId, objPage.strTitle, objPage, "Page")
    for strTarget, strWords in INSIDE.items():
        strPage, _, strTab = strTarget.partition(":")
        if strPage in dicEntries and fits(f"{strTab}\n{strWords}"):
            add(strTarget, strTab, dicEntries[strPage], dicEntries[strPage].strTitle)
    lstLists = [("world", "World setting", catalog.SETTINGS)] if blnWorld else []
    lstLists += [("paldefender", "PalDefender", guardlist.SETTINGS)] if blnGuard else []
    for blnNamed in (True, False):
        for strPage, strNote, lstSettings in lstLists:
            for objSetting in lstSettings if strPage in dicEntries else ():
                if fits(
                    objSetting.strLabel if blnNamed else f"{objSetting.strLabel}\n{objSetting.strHelp}\n{objSetting.strKey}"
                ):
                    add(f"{strPage}:{objSetting.strLabel}", objSetting.strLabel, dicEntries[strPage], strNote)
    return list(dicFound.values())[:MOST]
