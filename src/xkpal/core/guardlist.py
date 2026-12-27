"""Every setting of PalDefender, in plain words.

PalDefender is an anti-cheat made by Zvendson. It keeps its settings in Config.json. The
words here follow its own documentation for version 1.10.1. Settings that its public build
does nothing with are left out of this list, but they stay in the file as they are.
"""

from __future__ import annotations

import json
from collections.abc import Mapping

from .catalog import Setting, Type

# The Discord addresses sit one level deeper in the file.
INSIDE = "PalWebhooks."

GROUPS: tuple[tuple[str, str], ...] = (
    ("action", "When someone cheats"),
    ("checks", "Cheat checks"),
    ("pickup", "Pickups from afar"),
    ("access", "Who may join"),
    ("admins", "Admins"),
    ("chat", "Chat and names"),
    ("news", "Welcome and news"),
    ("rules", "Game rules"),
    ("log", "What it writes down"),
    ("discord", "Discord"),
    ("advanced", "Advanced"),
)

# Settings of PalDefender that do nothing in its public build, or that it looks after by itself.
IDLE = frozenset(
    {
        "version",
        "logNetworking",
        "logNetworkingToConsole",
        "logPlayerCaptures",
        "antiDupeEnabled",
        "antiDupeBuildRateLimitSeconds",
        "antiDupeDismantleRateLimitSeconds",
        "antiDupeShowBlockMessage",
        "antiDupeBuildMessage",
        "antiDupeDismantleMessage",
    }
)


def _flag(strKey: str, blnDefault: bool, strGroup: str, strLabel: str, strText: str = "") -> Setting:
    """Describes a switch."""
    return Setting(strKey, Type.BOOL, str(blnDefault), strGroup, strLabel, strText)


def _number(
    strKey: str,
    dblDefault: float,
    strGroup: str,
    strLabel: str,
    strText: str,
    tupLimits: tuple[float, float],
    strUnit: str = "",
) -> Setting:
    """Describes a number. A default without a decimal point makes it a whole number."""
    enmType = Type.INT if isinstance(dblDefault, int) else Type.RATE
    return Setting(strKey, enmType, str(dblDefault), strGroup, strLabel, strText, *tupLimits, strUnit=strUnit)


def _words(strKey: str, strGroup: str, strLabel: str, strText: str, strDefault: str = "") -> Setting:
    """Describes a sentence that players see."""
    return Setting(strKey, Type.WORDS, json.dumps(strDefault), strGroup, strLabel, strText)


def _lines(strKey: str, strGroup: str, strLabel: str, strText: str, *strDefault: str) -> Setting:
    """Describes a list."""
    return Setting(strKey, Type.LINES, json.dumps(strDefault), strGroup, strLabel, strText)


def _address(strName: str, strLabel: str, strText: str) -> Setting:
    """Describes a Discord webhook. Its address works like a password, so it is hidden like one."""
    return Setting(f"{INSIDE}webhookURL_{strName}", Type.SECRET, '""', "discord", strLabel, strText)


# The commands PalDefender counts as cheating when nobody changed the list.
CHEATS = [
    "give",
    "giveme",
    "giveitems",
    "give_exp",
    "giveme_exp",
    "givestats",
    "givemestats",
    "give_relic",
    "giveme_relic",
    "givebosstechpoints",
    "givemebosstechpoints",
    "givetechpoints",
    "givemetechpoints",
    "learntech",
    "givepal",
    "givemepal",
    "givepal_j",
    "givemepal_j",
    "giveegg",
    "givemeegg",
    "giveegg_j",
    "givemeegg_j",
    "jetragon",
    "catwaifu",
    "tp",
    "godmode",
    "spawnpal",
    "spawnpal_ex",
    "spawnnpc",
    "spawnpal_j",
    "spawnpal_ex_j",
    "resetoilrig",
    "TeleportToPlayer",
    "TeleportToMe",
]


SETTINGS: tuple[Setting, ...] = (
    _flag("shouldWarnCheaters", True, "action", "Warn the player"),
    _flag("shouldWarnCheatersReason", False, "action", "Say in the warning what was found"),
    _flag("shouldKickCheaters", True, "action", "Remove the player from the server", "They can come back."),
    _flag("shouldBanCheaters", False, "action", "Ban the player's account", "Leave this off until you trust the checks."),
    _flag(
        "shouldIPBanCheaters",
        False,
        "action",
        "Ban the player's address too",
        "Everyone in the same house, or on the same mobile network, is kept out with them.",
    ),
    _flag("announcePunishments", False, "action", "Tell everyone when a cheater is removed"),
    _flag("doActionUponIllegalPalStats", True, "action", "Also act on Pals with impossible stats"),
    _flag("doActionUponDoctorSurgiExploit", True, "action", "Also act on the Doctor Surgi trick"),
    # Checks
    _flag(
        "itemSpawnDetectionEnabled", True, "checks", "Items out of nowhere", "Blocks and reports players who create items."
    ),
    _flag("itemDupeDetectionEnabled", True, "checks", "Doubled items", "Blocks moving or buying less than nothing."),
    _flag("baseCampDupeDetectionEnabled", True, "checks", "Doubling things with a base"),
    _flag("inventoryProtectionEnabled", True, "checks", "Reaching into other players' bags"),
    _flag("containerAccessDetectionEnabled", True, "checks", "Opening other guilds' chests"),
    _flag("fleaMarketDetectionEnabled", True, "checks", "Tricks at the flea market"),
    _flag("dismantleDetectionEnabled", True, "checks", "Taking down other guilds' buildings"),
    _flag("renameDetectionEnabled", True, "checks", "Renaming other players"),
    _flag("liftDetectionEnabled", True, "checks", "Lifting players and other people's Pals"),
    _flag("pvpDetectionEnabled", True, "checks", "Damage to players while PvP is off"),
    _flag("forgedDamageDetectionEnabled", True, "checks", "Made-up damage"),
    _flag("damageCheatDetectionEnabled", True, "checks", "Too much damage", "Only written down. Nobody is removed for it."),
    _number(
        "damageCheatDetectionTolerancePercent",
        25.0,
        "checks",
        "Room for lag in the damage check",
        "Raise this if honest players are reported.",
        (0, 1000),
        "%",
    ),
    _number(
        "damageCheatDetectionWeaponBasePowerMultiplier",
        3.0,
        "checks",
        "Room for strong hits",
        "Bows and melee combos hit harder than the weapon says, so values near 1 report honest players.",
        (1, 100),
        "x",
    ),
    _flag("ammoCheatDetectionEnabled", True, "checks", "Endless ammunition"),
    _flag("staminaCheatDetectionEnabled", True, "checks", "Endless stamina", "Only written down. Nobody is removed for it."),
    _number(
        "staminaCheatDetectionThresholdSeconds",
        5.0,
        "checks",
        "Time without stamina before it counts",
        "",
        (1, 600),
        "s",
    ),
    _flag("flyDetectionEnabled", True, "checks", "Flying without a flying Pal"),
    _flag("interactionDistanceDetectionEnabled", True, "checks", "Using things from too far away"),
    _flag("lockedRecipeDetectionEnabled", True, "checks", "Crafting recipes that are still locked"),
    _flag("techPointDetectionEnabled", True, "checks", "Technology without enough points"),
    _flag("palSphereDetectionEnabled", True, "checks", "Using spheres they do not have"),
    _flag("palStatsDetectionEnabled", True, "checks", "Raising a Pal above the highest rank"),
    _flag("debugFunctionDetectionEnabled", True, "checks", "The game's developer functions"),
    _flag("preventUnsupportedWorkbenchRecipes", True, "checks", "Recipes at the wrong workbench"),
    _flag("preventDoctorSurgiExploit", True, "checks", "The Doctor Surgi trick"),
    _flag(
        "disableIllegalItemProtection",
        False,
        "checks",
        "Allow items that are not in the game",
        "Turn this on only if a mod on your server adds items.",
    ),
    # Pickups
    _flag("antiVacuumEnabled", True, "pickup", "Block picking things up from afar"),
    _number(
        "antiVacuumMaxPickupDistance", 800.0, "pickup", "Longest distance", "100 is one meter in the game.", (50, 1_000_000)
    ),
    _flag("antiVacuumBlockAutoPickup", True, "pickup", "Check normal pickups"),
    _flag("antiVacuumBlockEggPickup", True, "pickup", "Check eggs"),
    _flag("antiVacuumBlockRelicObtain", True, "pickup", "Check effigies"),
    _flag("antiVacuumBlockNoteObtain", True, "pickup", "Check notes"),
    _flag("antiVacuumShowBlockMessage", True, "pickup", "Tell the player why it was blocked"),
    _words(
        "antiVacuumBlockMessage",
        "pickup",
        "Message to the player",
        "Used when a pickup is blocked.",
        "You are too far away to pick up this item.",
    ),
    _number(
        "droppedPalPickupRange",
        99999,
        "pickup",
        "Longest distance to a dropped Pal",
        "100 is one meter in the game.",
        (0, 9_999_999),
    ),
    # Access
    _flag(
        "useWhitelist",
        False,
        "access",
        "Invited players only",
        "Keeps strangers out before they are in the world. The list is on the Players page.",
    ),
    _words(
        "whitelistMessage",
        "access",
        "Message to everyone else",
        "Shown when someone who is not invited tries to join.",
        "You are not whitelisted. You can apply for whitelist at *insert your discord link or whatever here*",
    ),
    _flag("steamidProtection", True, "access", "One account can be here only once"),
    _lines("bannedNames", "access", "Names that may not join", "One name on each line.", "anquan666", "Goldberg"),
    # Admins
    _flag(
        "useAdminWhitelist",
        True,
        "admins",
        "Admins only from known addresses",
        "Even with the admin password, nobody becomes admin in the game from another address.",
    ),
    _lines(
        "adminIPs",
        "admins",
        "Addresses of your admins",
        "One on each line. A star stands for any number: 192.168.1.*",
        "127.0.0.1",
    ),
    _flag("adminAutoLogin", False, "admins", "Make them admin when they join", "Without typing the password."),
    _flag("preventAdminPasswordInChat", True, "admins", "Keep the admin password out of the chat"),
    _flag("allowAdminCheats", False, "admins", "Let admins use cheat commands", "They also pass some of the checks."),
    _flag("allowGodmodeOnehit", False, "admins", "Let god mode kill with one hit"),
    # Chat
    _flag("chatBypassWait", True, "chat", "No waiting between messages"),
    _number("chatMessageMaxLen", 128, "chat", "Longest message", "", (1, 4096), "letters"),
    _lines(
        "bannedChatWords",
        "chat",
        "Words that are not allowed",
        "One on each line. Capitals make no difference.",
        "mmoexp",
        "mm0exp",
    ),
    _flag("disableRenaming", False, "chat", "Players keep their name"),
    _flag("disablePalRenaming", False, "chat", "Pals keep their name"),
    # News
    _lines(
        "MOTD",
        "news",
        "Welcome messages",
        "Each line is one message. {PlayerName}, {ServerName}, {ExpRate} and {PalCaptureRate} are filled in.",
        "Welcome {PlayerName} to {ServerName}!",
        "GlobalPalboxImport: {AllowGlobalPalboxImport}",
        "GlobalPalboxExport: {AllowGlobalPalboxExport}",
    ),
    _flag("announceConnections", False, "news", "Say who joins and leaves"),
    _flag("dontAnnounceAdminConnections", True, "news", "But not for admins"),
    _flag("announcePlayerDeaths", False, "news", "Say who died"),
    _flag("announceOpenOilrigBoxes", False, "news", "Say who opened an oil rig chest"),
    _flag("announceHelicopterKills", False, "news", "Say who shot down a helicopter"),
    _flag("announcePlayerSummons", False, "news", "Say who summoned a raid boss"),
    _flag("announceAdminSummons", False, "news", "Say when an admin summons a Pal"),
    _flag("announceAdminSummonsKill", True, "news", "Say who beat it"),
    # Rules
    _flag("blockEmergencyRespawn", True, "rules", "Block the emergency respawn in the menu"),
    _flag("disableButchering", False, "rules", "No butchering of Pals"),
    _number("pvpMaxToBuildingDamage", 100, "rules", "Most PvP damage to a building", "For one hit.", (0, 10_000_000)),
    _number("pvpMaxToPalDamage", 1000, "rules", "Most PvP damage to a Pal", "For one hit.", (0, 10_000_000)),
    _number(
        "pveMaxToPalBanThreshold",
        900_000,
        "rules",
        "Damage to a Pal that must be a cheat",
        "One hit above this counts as cheating.",
        (0, 100_000_000),
    ),
    _number(
        "treeLimiter",
        0.1,
        "rules",
        "Shortest time between felled trees",
        "Rockets that clear a forest at once make a server stutter.",
        (0, 60),
        "s",
    ),
    _number("OilrigGoalBoxLocktime", 300, "rules", "Wait before the oil rig chest opens", "", (0, 86_400), "s"),
    _number("palStatsMaxRank", -1, "rules", "Highest rank of a Pal", "-1 follows the game.", (-1, 1000)),
    _lines(
        "BannedCampWorker",
        "rules",
        "Pals that may not work at a base",
        "One ID on each line.",
        "KingWhale",
        "BOSS_KingWhale",
        "BOSS_KingWhale_otomo",
    ),
    _lines("bannedTechnologies", "rules", "Technology nobody may learn", "One ID on each line. It is taken away again."),
    # Log
    _flag(
        "logChat", True, "log", "Chat", "This app reads chat commands from it, with the player's account beside the name."
    ),
    _flag("logPlayerLogins", True, "log", "Joining and leaving"),
    _flag("logPlayerDeaths", True, "log", "Deaths and kills"),
    _flag("logPlayerBuildings", True, "log", "Building and dismantling"),
    _flag("logCraftings", True, "log", "Crafting"),
    _flag("logTechUnlocks", True, "log", "Technology"),
    _flag("logFleaMarket", True, "log", "The flea market"),
    _flag("logOpenOilrigBoxes", True, "log", "Oil rig chests"),
    _flag("logHelicopterKills", True, "log", "Helicopters"),
    _flag("logPlayerSummons", True, "log", "Raid bosses"),
    _flag("logSummonDamage", True, "log", "Every hit on a summoned Pal"),
    _flag("logPlayerDamage", False, "log", "Every hit by a player"),
    _flag("logAllDamage", False, "log", "Every hit at all", "This writes a lot on a busy server."),
    _flag("logRCON", False, "log", "Console commands"),
    _flag("logPlayerUID", False, "log", "Player IDs beside names"),
    _flag("logPlayerIP", True, "log", "Players' internet addresses", "Turn this off if you do not need them."),
    _flag("savePlayerIPs", True, "log", "Remember players' internet addresses", "Kept in Players.json."),
    # Discord
    _address("Chat", "Chat", "Everything said in the global chat."),
    _address("GuildChat", "Guild chat", ""),
    _address("Commands", "Commands", "Admin commands, and who used them."),
    _address("JoinLeave", "Joining and leaving", 'Needs "Say who joins and leaves".'),
    _address("Deaths", "Deaths", ""),
    _address("Summons", "Raid bosses", ""),
    _address("Oilrig", "Oil rigs and helicopters", ""),
    _address("AntiCheats", "Cheating", "Everything the checks found."),
    # Advanced
    _flag(
        "exitServerOnStartupFailure",
        True,
        "advanced",
        "Close the server when PalDefender cannot start",
        "Keeps an unprotected server offline. After a Palworld update this can close the server until PalDefender is updated.",
    ),
    _number("RCONTimeout", 31.0, "advanced", "Close a quiet console connection after", "", (1, 3600), "s"),
    _flag("RCONbase64", False, "advanced", "Send console commands in base64", "This app follows this setting by itself."),
    _lines(
        "adminCheats",
        "advanced",
        "Commands that count as cheating",
        "Blocked for admins unless cheat commands are allowed.",
        *CHEATS,
    ),
)

BY_KEY: Mapping[str, Setting] = {objSetting.strKey: objSetting for objSetting in SETTINGS}


def guess(strKey: str, varValue: object) -> Setting | None:
    """Describes a setting this list does not know, so a newer PalDefender never has hidden settings."""
    strText = "New in this version of PalDefender."
    if isinstance(varValue, bool):
        return Setting(strKey, Type.BOOL, str(varValue), "advanced", strKey, strText, blnDocumented=False)
    if isinstance(varValue, (int, float)):
        enmType = Type.INT if isinstance(varValue, int) else Type.RATE
        return Setting(strKey, enmType, str(varValue), "advanced", strKey, strText, blnDocumented=False)
    if isinstance(varValue, str):
        return Setting(strKey, Type.WORDS, json.dumps(varValue), "advanced", strKey, strText, blnDocumented=False)
    if isinstance(varValue, list) and all(isinstance(varItem, str) for varItem in varValue):
        return Setting(strKey, Type.LINES, json.dumps(varValue), "advanced", strKey, strText, blnDocumented=False)
    return None
