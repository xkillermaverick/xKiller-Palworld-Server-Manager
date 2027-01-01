"""Every world setting the server understands, in plain words.

Descriptions and limits follow Pocketpair's configuration page. Defaults follow the
settings file that ships with the server. A setting marked ``documented=False`` exists in
the server's own file but Pocketpair does not explain it, and the app says so.
"""

from __future__ import annotations

import contextlib
import difflib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from . import ini


class Type(StrEnum):
    """The kinds of value the settings file can hold."""

    BOOL = "bool"
    INT = "int"
    RATE = "rate"
    TEXT = "text"
    SECRET = "secret"  # noqa: S105
    CHOICE = "choice"
    PLATFORMS = "platforms"
    LIST = "list"
    # Free text and lists of free text. Both are kept as JSON, so any character is safe in them.
    WORDS = "words"
    LINES = "lines"
    # Like words, but short enough for a place beside its name.
    ANY = "any"


@dataclass(frozen=True, slots=True)
class Setting:
    """One setting of the game, with its limits and its words on the screen."""

    strKey: str
    enmType: Type
    strDefault: str
    strGroup: str
    strLabel: str
    strHelp: str = ""
    dblMinimum: float | None = None
    dblMaximum: float | None = None
    tupChoices: tuple[tuple[str, str], ...] = ()
    strUnit: str = ""
    blnDocumented: bool = True


GROUPS: tuple[tuple[str, str], ...] = (
    ("server", "Server"),
    ("players", "Players and chat"),
    ("world", "World"),
    ("survival", "Player survival"),
    ("pals", "Pals"),
    ("items", "Items"),
    ("bases", "Bases and buildings"),
    ("guilds", "Guilds"),
    ("death", "Death"),
    ("pvp", "PvP"),
    ("network", "Network"),
    ("advanced", "Advanced"),
)

PLATFORMS = ("Steam", "Xbox", "PS5", "Mac", "Epic")

B, N, R, T, S, C = Type.BOOL, Type.INT, Type.RATE, Type.TEXT, Type.SECRET, Type.CHOICE
ONE = "1.000000"


def _rate(strKey: str, strGroup: str, strLabel: str, strText: str = "", **varExtra: object) -> Setting:
    """Describes a setting that is a multiplier or another decimal number."""
    dicOptions: dict[str, object] = {"dblMinimum": 0.0, "dblMaximum": 1000.0, "strUnit": "x", **varExtra}
    return Setting(strKey, R, str(dicOptions.pop("strDefault", ONE)), strGroup, strLabel, strText, **dicOptions)  # type: ignore[arg-type]


def _flag(
    strKey: str, strGroup: str, strLabel: str, blnDefault: bool, strText: str = "", blnDocumented: bool = True
) -> Setting:
    """Describes a setting that is on or off."""
    return Setting(strKey, B, str(blnDefault), strGroup, strLabel, strText, blnDocumented=blnDocumented)


SETTINGS: tuple[Setting, ...] = (
    # Server
    Setting("ServerName", T, '"Default Palworld Server"', "server", "Server name", "Shown to players when they join."),
    Setting("ServerDescription", T, '""', "server", "Description", "A short line about your server."),
    Setting("ServerPassword", S, '""', "server", "Join password", "Leave empty to allow everyone."),
    Setting(
        "AdminPassword",
        S,
        '""',
        "server",
        "Admin password",
        "Needed for admin commands and for this app.",
    ),
    Setting("ServerPlayerMaxNum", N, "32", "server", "Player limit", "", 1, 128),
    Setting(
        "CrossplayPlatforms",
        Type.PLATFORMS,
        "(Steam,Xbox,PS5,Mac,Epic)",
        "server",
        "Platforms allowed to join",
    ),
    _flag("bAllowClientMod", "server", "Allow modded players", True),
    _flag(
        "bIsUseBackupSaveData",
        "server",
        "The game's own backups",
        True,
        "About 30 copies beside the world, on the same disk. Backups shows them, and who makes which.",
    ),
    Setting(
        "AutoSaveSpan",
        R,
        "30.000000",
        "server",
        "Autosave interval",
        "",
        1,
        86400,
        strUnit="seconds",
        blnDocumented=False,
    ),
    # Players and chat
    _flag("bShowPlayerList", "players", "Player list in the pause menu", False),
    _flag("bIsShowJoinLeftMessage", "players", "Announce when players join or leave", True),
    Setting("ChatPostLimitPerMinute", N, "30", "players", "Chat messages per minute", "Most one player can send.", 0, 10000),
    _flag("bEnableVoiceChat", "players", "Voice chat", False),
    Setting(
        "VoiceChatMaxVolumeDistance",
        R,
        "3000.000000",
        "players",
        "Full-volume voice distance",
        "Voices stay at full volume up to this distance.",
        0,
        1000000,
    ),
    Setting(
        "VoiceChatZeroVolumeDistance",
        R,
        "15000.000000",
        "players",
        "Silent voice distance",
        "Voices cannot be heard past this distance.",
        0,
        1000000,
    ),
    _flag("bEnableFastTravel", "players", "Fast travel", True),
    _flag("bEnableFastTravelOnlyBaseCamp", "players", "Fast travel between bases only", False),
    _flag("bIsStartLocationSelectByMap", "players", "Choose starting location", False),
    _flag("bExistPlayerAfterLogout", "players", "Players sleep in place after logging out", False),
    _flag("bEnableNonLoginPenalty", "players", "Penalty for not logging in", True, blnDocumented=False),
    _flag("bAllowEnhanceStat_Health", "players", "Allow stat points in health", True),
    _flag("bAllowEnhanceStat_Attack", "players", "Allow stat points in attack", True),
    _flag("bAllowEnhanceStat_Stamina", "players", "Allow stat points in stamina", True),
    _flag("bAllowEnhanceStat_Weight", "players", "Allow stat points in carry weight", True),
    _flag("bAllowEnhanceStat_WorkSpeed", "players", "Allow stat points in work speed", True),
    _flag("bEnableAimAssistPad", "players", "Aim assist on controllers", True),
    _flag("bEnableAimAssistKeyboard", "players", "Aim assist on keyboard", False, blnDocumented=False),
    # World
    Setting(
        "Difficulty",
        C,
        "None",
        "world",
        "Difficulty",
        tupChoices=(("None", "Custom (use the values below)"), ("Casual", "Casual"), ("Normal", "Normal"), ("Hard", "Hard")),
        blnDocumented=False,
    ),
    _rate("DayTimeSpeedRate", "world", "Day speed", "Higher makes days pass sooner."),
    _rate("NightTimeSpeedRate", "world", "Night speed", "Higher makes nights pass sooner."),
    _rate("ExpRate", "world", "XP rate"),
    _rate("WorkSpeedRate", "world", "Work speed", blnDocumented=False),
    _rate("CollectionDropRate", "world", "Gathering yield"),
    _rate("CollectionObjectHpRate", "world", "Resource health"),
    _rate("CollectionObjectRespawnSpeedRate", "world", "Resource respawn time", "Lower brings them back sooner."),
    _rate("EnemyDropItemRate", "world", "Enemy drops"),
    _rate(
        "FishingDifficultyRate",
        "world",
        "Fishing difficulty",
        "From 0.1 (easiest) to 1.0.",
        dblMinimum=0.1,
        dblMaximum=1.0,
    ),
    Setting(
        "SupplyDropSpan",
        N,
        "180",
        "world",
        "Supply drop interval",
        "Also covers meteorites.",
        0,
        100000,
        strUnit="minutes",
    ),
    _flag("bEnableInvaderEnemy", "world", "Raids on bases", True),
    _flag("bAllowEnemyCampSpawnNearBaseCamp", "world", "Enemy camps can appear near bases", False),
    _flag("EnablePredatorBossPal", "world", "Predator boss Pals", True, blnDocumented=False),
    Setting(
        "RandomizerType",
        C,
        "None",
        "world",
        "Random Pal locations",
        tupChoices=(("None", "Off"), ("Region", "Shuffled by region"), ("All", "Fully random")),
    ),
    Setting("RandomizerSeed", T, '""', "world", "Random seed", "Used only when random Pal locations are on."),
    _flag(
        "bIsRandomizerPalLevelRandom",
        "world",
        "Fully random wild Pal levels",
        False,
        "Off keeps levels within the range each area is meant to have.",
    ),
    # Player survival
    _rate("PlayerDamageRateAttack", "survival", "Damage players deal"),
    _rate("PlayerDamageRateDefense", "survival", "Damage players take"),
    _rate("PlayerStomachDecreaceRate", "survival", "Player hunger"),
    _rate("PlayerStaminaDecreaceRate", "survival", "Player stamina use"),
    _rate("PlayerAutoHPRegeneRate", "survival", "Player healing over time"),
    _rate("PlayerAutoHpRegeneRateInSleep", "survival", "Player healing while asleep"),
    # Pals
    _rate("PalCaptureRate", "pals", "Capture chance"),
    _rate("PalSpawnNumRate", "pals", "Number of wild Pals", "Higher values slow the server down."),
    Setting(
        "PalEggDefaultHatchingTime",
        R,
        ONE,
        "pals",
        "Time to hatch a huge egg",
        "Other eggs take time too.",
        0,
        10000,
        strUnit="hours",
    ),
    _rate("PalDamageRateAttack", "pals", "Damage Pals deal"),
    _rate("PalDamageRateDefense", "pals", "Damage Pals take"),
    _rate("PalStomachDecreaceRate", "pals", "Pal hunger"),
    _rate("PalStaminaDecreaceRate", "pals", "Pal stamina use"),
    _rate("PalAutoHPRegeneRate", "pals", "Pal healing over time"),
    _rate("PalAutoHpRegeneRateInSleep", "pals", "Pal healing in the Palbox"),
    _rate("MonsterFarmActionSpeedRate", "pals", "Ranch production speed"),
    _flag("bAllowGlobalPalboxExport", "pals", "Save Pals to the Global Palbox", True),
    _flag("bAllowGlobalPalboxImport", "pals", "Load Pals from the Global Palbox", False),
    # Items
    _rate("ItemWeightRate", "items", "Item weight"),
    _rate("ItemCorruptionMultiplier", "items", "Item spoilage"),
    _rate("EquipmentDurabilityDamageRate", "items", "Equipment wear"),
    Setting(
        "DenyTechnologyList",
        Type.LIST,
        "",
        "items",
        "Blocked technologies",
        "Technology IDs separated by commas, for example GrapplingGun, GuildChest.",
    ),
    Setting("DropItemMaxNum", N, "3000", "items", "Dropped item limit", "", 0, 1000000, blnDocumented=False),
    Setting(
        "DropItemAliveMaxHours",
        R,
        ONE,
        "items",
        "Dropped item lifetime",
        "",
        0,
        100000,
        strUnit="hours",
        blnDocumented=False,
    ),
    Setting(
        "PhysicsActiveDropItemMaxNum",
        N,
        "-1",
        "items",
        "Dropped items that can roll and fall",
        "Use -1 for the game's own choice.",
        -1,
        1000000,
    ),
    # Bases and buildings
    Setting("BaseCampMaxNum", N, "128", "bases", "Base limit", "", 0, 100000),
    Setting(
        "BaseCampMaxNumInGuild",
        N,
        "4",
        "bases",
        "Bases per guild",
        "Up to 10. Higher values slow the server down.",
        1,
        10,
    ),
    Setting(
        "BaseCampWorkerMaxNum",
        N,
        "15",
        "bases",
        "Pals per base",
        "Up to 50. Higher is slower. Move extra Pals to the Palbox before you lower it.",
        1,
        50,
    ),
    Setting("MaxBuildingLimitNum", N, "0", "bases", "Building limit per player", "0 means no limit.", 0, 10000000),
    Setting(
        "MaxBuildingLimitNumPerPlayer",
        N,
        "0",
        "bases",
        "Building limit per player (newer setting)",
        "",
        0,
        10000000,
        blnDocumented=False,
    ),
    _rate("BuildObjectHpRate", "bases", "Building health", blnDocumented=False),
    _rate("BuildObjectDamageRate", "bases", "Damage to buildings"),
    _rate("BuildObjectDeteriorationDamageRate", "bases", "Building decay"),
    _flag("bBuildAreaLimit", "bases", "Block building near fast travel points", False),
    _flag(
        "bInvisibleOtherGuildBaseCampAreaFX",
        "bases",
        "Hide other guilds' base borders",
        False,
    ),
    _flag("bEnableBuildingPlayerUIdDisplay", "bases", "Show who built each structure", False),
    # Guilds
    Setting("GuildPlayerMaxNum", N, "20", "guilds", "Players per guild", "", 1, 1000),
    Setting("GuildRejoinCooldownMinutes", N, "0", "guilds", "Guild rejoin delay", "", 0, 1000000, strUnit="minutes"),
    _flag(
        "bAutoResetGuildNoOnlinePlayers",
        "guilds",
        "Delete the bases of inactive guilds",
        False,
        "Removes a guild's buildings and base Pals when nobody in it logs in for the time below.",
    ),
    Setting(
        "AutoResetGuildTimeNoOnlinePlayers",
        R,
        "72.000000",
        "guilds",
        "Time before a guild counts as inactive",
        "Used only when deleting inactive guilds' bases is on.",
        0,
        1000000,
        strUnit="hours",
    ),
    Setting(
        "AutoTransferMasterThresholdDays",
        N,
        "14",
        "guilds",
        "Days before guild leadership moves on",
        "",
        0,
        100000,
        strUnit="days",
        blnDocumented=False,
    ),
    # Death
    Setting(
        "DeathPenalty",
        C,
        "Item",
        "death",
        "What players drop",
        tupChoices=(
            ("None", "Nothing"),
            ("Item", "Items, but not equipment"),
            ("ItemAndEquipment", "Items and equipment"),
            ("All", "Everything, including their Pals"),
        ),
    ),
    _flag("bPalLost", "death", "Lose Pals forever on death", False),
    _flag("bHardcore", "death", "Hardcore", False, "Players cannot respawn after they die."),
    _flag("bCharacterRecreateInHardcore", "death", "Allow a new character after a hardcore death", False),
    Setting("BlockRespawnTime", R, "5.000000", "death", "Respawn delay", "", 0, 100000, strUnit="seconds"),
    Setting(
        "RespawnPenaltyDurationThreshold",
        R,
        "0.000000",
        "death",
        "Quick-death window",
        "Dying again within this time makes the next respawn take longer.",
        0,
        1000000,
        strUnit="seconds",
    ),
    _rate("RespawnPenaltyTimeScale", "death", "Longer respawn after a quick death", strDefault="2.000000"),
    # PvP
    _flag("bIsPvP", "pvp", "PvP", False, "PvP needs this and the next two settings turned on."),
    _flag("bEnablePlayerToPlayerDamage", "pvp", "Damage between players", False),
    _flag("bEnableDefenseOtherGuildPlayer", "pvp", "Bases defend against other guilds", False),
    _flag("bEnableFriendlyFire", "pvp", "Friendly fire", False, blnDocumented=False),
    _flag("bCanPickupOtherGuildDeathPenaltyDrop", "pvp", "Pick up what other guilds drop on death", False),
    _flag("bAdditionalDropItemWhenPlayerKillingInPvPMode", "pvp", "Drop a special item when a player is killed", False),
    Setting(
        "AdditionalDropItemWhenPlayerKillingInPvPMode",
        T,
        '"PlayerDropItem"',
        "pvp",
        "Special item ID",
        "The default drops the Champion's Emblem.",
    ),
    Setting("AdditionalDropItemNumWhenPlayerKillingInPvPMode", N, "1", "pvp", "How many special items drop", "", 0, 10000),
    _flag("bDisplayPvPItemNumOnWorldMap_BaseCamp", "pvp", "Show each base's PvP items on the map", False),
    _flag("bDisplayPvPItemNumOnWorldMap_Player", "pvp", "Show players and their PvP items on the map", False),
    # Network
    _flag(
        "RESTAPIEnabled",
        "network",
        "REST API",
        False,
        "This app needs it for players, messages and saves.",
    ),
    Setting(
        "RESTAPIPort",
        N,
        "8212",
        "network",
        "REST API port",
        "Keep this port closed on your router.",
        1,
        65535,
    ),
    Setting("PublicIP", T, '""', "network", "Public IP address", "Community servers only. Leave empty to detect it."),
    Setting(
        "PublicPort",
        N,
        "8211",
        "network",
        "Public port",
        "Community servers only.",
        1,
        65535,
    ),
    _flag(
        "RCONEnabled",
        "network",
        "RCON",
        False,
        "Only needed for typed commands on the Console page.",
    ),
    Setting("RCONPort", N, "25575", "network", "RCON port", "", 1, 65535),
    Setting("LogFormatType", C, "Text", "network", "Log format", tupChoices=(("Text", "Text"), ("Json", "JSON"))),
    Setting("Region", T, '""', "network", "Region", blnDocumented=False),
    # Advanced
    Setting(
        "ServerReplicatePawnCullDistance",
        R,
        "15000.000000",
        "advanced",
        "Pal sync distance",
        "From 5000 to 15000. Lower values can help a busy server.",
        5000,
        15000,
        strUnit="cm",
    ),
    Setting(
        "ItemContainerForceMarkDirtyInterval",
        R,
        ONE,
        "advanced",
        "Chest refresh interval",
        "",
        0,
        100000,
        strUnit="seconds",
    ),
    Setting("CoopPlayerMaxNum", N, "4", "advanced", "Co-op player limit", "", 1, 1000, blnDocumented=False),
    _flag("bIsMultiplay", "advanced", "Multiplayer", False, blnDocumented=False),
    _flag("bUseAuth", "advanced", "Check player accounts", True, blnDocumented=False),
    Setting(
        "BanListURL",
        T,
        '"https://b.palworldgame.com/api/banlist.txt"',
        "advanced",
        "Shared ban list address",
        blnDocumented=False,
    ),
    _flag("bActiveUNKO", "advanced", "Pal droppings", False, blnDocumented=False),
    Setting("DropItemMaxNum_UNKO", N, "100", "advanced", "Pal dropping limit", "", 0, 1000000, blnDocumented=False),
    Setting(
        "BuildingNameDisplayCacheTTLSeconds",
        N,
        "60",
        "advanced",
        "Builder name refresh time",
        "",
        0,
        1000000,
        strUnit="seconds",
        blnDocumented=False,
    ),
    Setting(
        "PlayerDataPalStorageUpdateCheckTickInterval",
        R,
        ONE,
        "advanced",
        "Pal storage check interval",
        "",
        0,
        100000,
        strUnit="seconds",
        blnDocumented=False,
    ),
    Setting(
        "AutoTransferMasterCheckIntervalSeconds",
        R,
        "3600.000000",
        "advanced",
        "Guild leadership check interval",
        "",
        0,
        10000000,
        strUnit="seconds",
        blnDocumented=False,
    ),
    Setting(
        "MaxProductionReservationNum",
        N,
        "9999",
        "advanced",
        "Production queue limit",
        "",
        0,
        1000000,
        blnDocumented=False,
    ),
    Setting("MaxGuildsPerFrame", N, "10", "advanced", "Guilds processed at a time", "", 1, 100000, blnDocumented=False),
)

BY_KEY: Mapping[str, Setting] = {objSetting.strKey: objSetting for objSetting in SETTINGS}

# What settings were called before, or in guides that got them wrong.
RENAMED = {
    "busedefenseotherguildplayer": "bEnableDefenseOtherGuildPlayer",
    "bdeathpenalty": "DeathPenalty",
}
SECRET_KEYS = frozenset(objSetting.strKey for objSetting in SETTINGS if objSetting.enmType is Type.SECRET)


def meant(strKey: str, dicKnown: Mapping[str, str]) -> str | None:
    """The setting that somebody meant with a name the game does not have. ``dicKnown`` gives them by small letters."""
    if strRight := dicKnown.get(strKey.lower()) or RENAMED.get(strKey.lower()):
        return strRight
    lstClose = difflib.get_close_matches(strKey.lower(), dicKnown, 1, 0.86)
    return dicKnown[lstClose[0]] if lstClose else None


class SettingError(ValueError):
    """A value the game would not accept."""

    pass


def to_python(objSetting: Setting, strRaw: str) -> bool | int | float | str | list[str]:
    """Turn a raw value into something a control can show. Unusable values give the default."""
    strRaw = strRaw.strip()
    if objSetting.enmType is Type.BOOL:
        return strRaw.lower() in ("true", "1")
    if objSetting.enmType in (Type.INT, Type.RATE):
        try:
            dblNumber = float(strRaw)
            if not math.isfinite(dblNumber):
                raise ValueError
        except ValueError:
            dblNumber = float(objSetting.strDefault)
        return round(dblNumber) if objSetting.enmType is Type.INT else dblNumber
    if objSetting.enmType in (Type.PLATFORMS, Type.LIST):
        strInner = strRaw[1:-1] if strRaw.startswith("(") and strRaw.endswith(")") else strRaw
        return [strName for strPart in strInner.split(",") if (strName := ini.unquote(strPart))]
    if objSetting.enmType in (Type.WORDS, Type.LINES, Type.ANY):
        for strText in (strRaw, objSetting.strDefault):
            with contextlib.suppress(ValueError):
                varValue = json.loads(strText)
                if isinstance(varValue, list if objSetting.enmType is Type.LINES else str):
                    return varValue
        return [] if objSetting.enmType is Type.LINES else ""
    return ini.unquote(strRaw)


def to_raw(objSetting: Setting, varValue: object) -> str:
    """Check a value and write it the way the game expects."""
    if objSetting.enmType is Type.BOOL:
        return "True" if varValue else "False"
    if objSetting.enmType in (Type.INT, Type.RATE):
        dblNumber = float(varValue)  # type: ignore[arg-type]
        if not math.isfinite(dblNumber):
            raise SettingError(f"{objSetting.strLabel} needs a number.")
        if objSetting.dblMinimum is not None and dblNumber < objSetting.dblMinimum:
            raise SettingError(f"{objSetting.strLabel} cannot be lower than {objSetting.dblMinimum:g}.")
        if objSetting.dblMaximum is not None and dblNumber > objSetting.dblMaximum:
            raise SettingError(f"{objSetting.strLabel} cannot be higher than {objSetting.dblMaximum:g}.")
        return str(round(dblNumber)) if objSetting.enmType is Type.INT else f"{dblNumber:.6f}"
    if objSetting.enmType is Type.CHOICE:
        # The game may add choices before this list learns them, so an unknown one is kept.
        strText = str(varValue)
        if not strText.replace("_", "").isalnum():
            raise SettingError(f"{objSetting.strLabel} has an unusable value.")
        return strText
    if objSetting.enmType is Type.PLATFORMS:
        lstNames = [str(strName) for strName in varValue]  # type: ignore[attr-defined]
        if not lstNames:
            raise SettingError("Choose at least one platform that can join.")
        # They are written without quotes, so anything but a plain word could change other settings along with this one.
        if not all(strName.isascii() and strName.isalnum() for strName in lstNames):
            raise SettingError(f"{objSetting.strLabel} has an unusable value.")
        return "(" + ",".join(lstNames) + ")"
    if objSetting.enmType is Type.LIST:
        lstNames = [str(strName).strip() for strName in varValue if str(strName).strip()]  # type: ignore[attr-defined]
        for strName in lstNames:
            if not strName.replace("_", "").isalnum():
                raise SettingError(f"{strName!r} is not a technology ID.")
        return "(" + ",".join(f'"{strName}"' for strName in lstNames) + ")" if lstNames else ""
    if objSetting.enmType in (Type.WORDS, Type.ANY):
        return json.dumps(str(varValue), ensure_ascii=False)
    if objSetting.enmType is Type.LINES:
        lstLines = [str(strLine).strip() for strLine in varValue if str(strLine).strip()]  # type: ignore[attr-defined]
        return json.dumps(lstLines, ensure_ascii=False)
    try:
        return ini.quote(str(varValue))
    except ini.IniError as excError:
        raise SettingError(f"{objSetting.strLabel}: {excError}") from excError


def unknown(dicValues: Mapping[str, str]) -> list[Setting]:
    """Settings a newer server has and this list does not, so an update never hides them."""
    lstFound = []
    for strKey, strRaw in dicValues.items():
        if strKey in BY_KEY:
            continue
        enmKind = T if strRaw.startswith('"') else B if strRaw.lower() in ("true", "false") else C
        if enmKind is C:
            with contextlib.suppress(ValueError):
                enmKind = R if "." in strRaw and math.isfinite(float(strRaw)) else N if math.isfinite(float(strRaw)) else C
        if enmKind is C and not strRaw.replace("_", "").isalnum():
            continue
        lstFound.append(
            Setting(strKey, enmKind, strRaw, "advanced", strKey, "New in this version of the server.", blnDocumented=False)
        )
    return lstFound


def same(objSetting: Setting, strLeft: str, strRight: str) -> bool:
    """Says if two texts mean the same value, for example 1 and 1.000000."""
    return to_python(objSetting, strLeft) == to_python(objSetting, strRight)
