"""Every world setting the server understands, in plain words.

Descriptions and limits follow Pocketpair's configuration page. Defaults follow the
settings file that ships with the server. A setting marked ``documented=False`` exists in
the server's own file but Pocketpair does not explain it, and the app says so.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from . import ini


class Type(StrEnum):
    BOOL = "bool"
    INT = "int"
    RATE = "rate"
    TEXT = "text"
    SECRET = "secret"  # noqa: S105
    CHOICE = "choice"
    PLATFORMS = "platforms"
    LIST = "list"


@dataclass(frozen=True, slots=True)
class Setting:
    key: str
    type: Type
    default: str
    group: str
    label: str
    help: str = ""
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[tuple[str, str], ...] = ()
    unit: str = ""
    documented: bool = True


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


def _rate(key: str, group: str, label: str, text: str = "", **extra: object) -> Setting:
    options: dict[str, object] = {"minimum": 0.0, "maximum": 1000.0, "unit": "x", **extra}
    return Setting(key, R, str(options.pop("default", ONE)), group, label, text, **options)  # type: ignore[arg-type]


def _flag(key: str, group: str, label: str, default: bool, text: str = "", documented: bool = True) -> Setting:
    return Setting(key, B, str(default), group, label, text, documented=documented)


SETTINGS: tuple[Setting, ...] = (
    # Server
    Setting("ServerName", T, '"Default Palworld Server"', "server", "Server name", "Shown to players when they join."),
    Setting("ServerDescription", T, '""', "server", "Description", "A short line about your server."),
    Setting("ServerPassword", S, '""', "server", "Join password", "Leave empty to let anyone in."),
    Setting(
        "AdminPassword",
        S,
        '""',
        "server",
        "Admin password",
        "Needed for admin commands in the game and for this app to talk to the server.",
    ),
    Setting("ServerPlayerMaxNum", N, "32", "server", "Most players at once", "", 1, 128),
    Setting(
        "CrossplayPlatforms",
        Type.PLATFORMS,
        "(Steam,Xbox,PS5,Mac,Epic)",
        "server",
        "Platforms allowed to join",
    ),
    _flag("bAllowClientMod", "server", "Let players with mods join", True),
    _flag(
        "bIsUseBackupSaveData",
        "server",
        "Let the game keep its own world backups",
        True,
        "Uses more disk activity. These are separate from the backups this app makes.",
    ),
    Setting(
        "AutoSaveSpan",
        R,
        "30.000000",
        "server",
        "Time between autosaves",
        "",
        1,
        86400,
        unit="seconds",
        documented=False,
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
    _flag("bIsStartLocationSelectByMap", "players", "Let new players pick where they start", False),
    _flag("bExistPlayerAfterLogout", "players", "Players sleep in place after logging out", False),
    _flag("bEnableNonLoginPenalty", "players", "Penalty for not logging in", True, documented=False),
    _flag("bAllowEnhanceStat_Health", "players", "Allow stat points in health", True),
    _flag("bAllowEnhanceStat_Attack", "players", "Allow stat points in attack", True),
    _flag("bAllowEnhanceStat_Stamina", "players", "Allow stat points in stamina", True),
    _flag("bAllowEnhanceStat_Weight", "players", "Allow stat points in carry weight", True),
    _flag("bAllowEnhanceStat_WorkSpeed", "players", "Allow stat points in work speed", True),
    _flag("bEnableAimAssistPad", "players", "Aim assist on controllers", True),
    _flag("bEnableAimAssistKeyboard", "players", "Aim assist on keyboard", False, documented=False),
    # World
    Setting(
        "Difficulty",
        C,
        "None",
        "world",
        "Difficulty",
        choices=(("None", "Custom (use the values below)"), ("Casual", "Casual"), ("Normal", "Normal"), ("Hard", "Hard")),
        documented=False,
    ),
    _rate("DayTimeSpeedRate", "world", "Day speed", "Higher makes days pass sooner."),
    _rate("NightTimeSpeedRate", "world", "Night speed", "Higher makes nights pass sooner."),
    _rate("ExpRate", "world", "Experience gained"),
    _rate("WorkSpeedRate", "world", "Work speed", documented=False),
    _rate("CollectionDropRate", "world", "Items from gathering"),
    _rate("CollectionObjectHpRate", "world", "Health of trees and rocks"),
    _rate(
        "CollectionObjectRespawnSpeedRate", "world", "Time for trees and rocks to return", "Lower brings them back sooner."
    ),
    _rate("EnemyDropItemRate", "world", "Items dropped by enemies"),
    _rate(
        "FishingDifficultyRate",
        "world",
        "Fishing difficulty",
        "From 0.1 (easiest) to 1.0.",
        minimum=0.1,
        maximum=1.0,
    ),
    Setting(
        "SupplyDropSpan",
        N,
        "180",
        "world",
        "Time between supply drops",
        "Also covers meteorites.",
        0,
        100000,
        unit="minutes",
    ),
    _flag("bEnableInvaderEnemy", "world", "Raids on bases", True),
    _flag("bAllowEnemyCampSpawnNearBaseCamp", "world", "Enemy camps can appear near bases", False),
    _flag("EnablePredatorBossPal", "world", "Predator boss Pals", True, documented=False),
    Setting(
        "RandomizerType",
        C,
        "None",
        "world",
        "Random Pal locations",
        choices=(("None", "Off"), ("Region", "Shuffled by region"), ("All", "Fully random")),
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
    _rate("PlayerStomachDecreaceRate", "survival", "How fast players get hungry"),
    _rate("PlayerStaminaDecreaceRate", "survival", "How fast players use stamina"),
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
        unit="hours",
    ),
    _rate("PalDamageRateAttack", "pals", "Damage Pals deal"),
    _rate("PalDamageRateDefense", "pals", "Damage Pals take"),
    _rate("PalStomachDecreaceRate", "pals", "How fast Pals get hungry"),
    _rate("PalStaminaDecreaceRate", "pals", "How fast Pals use stamina"),
    _rate("PalAutoHPRegeneRate", "pals", "Pal healing over time"),
    _rate("PalAutoHpRegeneRateInSleep", "pals", "Pal healing in the Palbox"),
    _rate("MonsterFarmActionSpeedRate", "pals", "Ranch production speed"),
    _flag("bAllowGlobalPalboxExport", "pals", "Save Pals to the Global Palbox", True),
    _flag("bAllowGlobalPalboxImport", "pals", "Load Pals from the Global Palbox", False),
    # Items
    _rate("ItemWeightRate", "items", "Item weight"),
    _rate("ItemCorruptionMultiplier", "items", "How fast items spoil"),
    _rate("EquipmentDurabilityDamageRate", "items", "How fast equipment wears out"),
    Setting(
        "DenyTechnologyList",
        Type.LIST,
        "",
        "items",
        "Blocked technologies",
        "Technology IDs separated by commas, for example GrapplingGun, GuildChest.",
    ),
    Setting("DropItemMaxNum", N, "3000", "items", "Most dropped items in the world", "", 0, 1000000, documented=False),
    Setting(
        "DropItemAliveMaxHours",
        R,
        ONE,
        "items",
        "How long dropped items stay",
        "",
        0,
        100000,
        unit="hours",
        documented=False,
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
    Setting("BaseCampMaxNum", N, "128", "bases", "Most bases on the server", "", 0, 100000),
    Setting(
        "BaseCampMaxNumInGuild",
        N,
        "4",
        "bases",
        "Most bases per guild",
        "Up to 10. Higher values slow the server down.",
        1,
        10,
    ),
    Setting(
        "BaseCampWorkerMaxNum",
        N,
        "15",
        "bases",
        "Most Pals working at a base",
        "Up to 50. Higher values slow the server down. Move Pals to the Palbox before you lower this, "
        "because the ones above the new limit can be lost.",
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
        documented=False,
    ),
    _rate("BuildObjectHpRate", "bases", "Building health", documented=False),
    _rate("BuildObjectDamageRate", "bases", "Damage to buildings"),
    _rate("BuildObjectDeteriorationDamageRate", "bases", "How fast buildings decay"),
    _flag("bBuildAreaLimit", "bases", "Block building near fast travel points", False),
    _flag(
        "bInvisibleOtherGuildBaseCampAreaFX",
        "bases",
        "Hide other guilds' base borders",
        False,
    ),
    _flag("bEnableBuildingPlayerUIdDisplay", "bases", "Show who built each structure", False),
    # Guilds
    Setting("GuildPlayerMaxNum", N, "20", "guilds", "Most players in a guild", "", 1, 1000),
    Setting("GuildRejoinCooldownMinutes", N, "0", "guilds", "Wait before rejoining a guild", "", 0, 1000000, unit="minutes"),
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
        unit="hours",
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
        unit="days",
        documented=False,
    ),
    # Death
    Setting(
        "DeathPenalty",
        C,
        "Item",
        "death",
        "What players drop",
        choices=(
            ("None", "Nothing"),
            ("Item", "Items, but not equipment"),
            ("ItemAndEquipment", "Items and equipment"),
            ("All", "Everything, including their Pals"),
        ),
    ),
    _flag("bPalLost", "death", "Lose Pals forever on death", False),
    _flag("bHardcore", "death", "Hardcore", False, "Players cannot respawn after they die."),
    _flag("bCharacterRecreateInHardcore", "death", "Allow a new character after a hardcore death", False),
    Setting("BlockRespawnTime", R, "5.000000", "death", "Wait before respawning", "", 0, 100000, unit="seconds"),
    Setting(
        "RespawnPenaltyDurationThreshold",
        R,
        "0.000000",
        "death",
        "Quick-death window",
        "Dying again within this time makes the next respawn take longer.",
        0,
        1000000,
        unit="seconds",
    ),
    _rate("RespawnPenaltyTimeScale", "death", "Longer respawn after a quick death", default="2.000000"),
    # PvP
    _flag("bIsPvP", "pvp", "PvP", False, "PvP needs this and the next two settings turned on."),
    _flag("bEnablePlayerToPlayerDamage", "pvp", "Players can hurt each other", False),
    _flag("bEnableDefenseOtherGuildPlayer", "pvp", "Bases defend against other guilds", False),
    _flag("bEnableFriendlyFire", "pvp", "Friendly fire", False, documented=False),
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
        "Let this app talk to the server",
        False,
        "Turns on the server's REST API. Player lists, messages, saves and safe shutdowns need it.",
    ),
    Setting(
        "RESTAPIPort",
        N,
        "8212",
        "network",
        "REST API port",
        "Keep this port closed on your router. It is only for this computer.",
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
        "Community servers only. This does not change the port the server listens on.",
        1,
        65535,
    ),
    _flag(
        "RCONEnabled",
        "network",
        "RCON",
        False,
        "Only needed for typed commands on the Console page. Pocketpair plans to remove it.",
    ),
    Setting("RCONPort", N, "25575", "network", "RCON port", "", 1, 65535),
    Setting("LogFormatType", C, "Text", "network", "Log format", choices=(("Text", "Text"), ("Json", "JSON"))),
    Setting("Region", T, '""', "network", "Region", documented=False),
    # Advanced
    Setting(
        "ServerReplicatePawnCullDistance",
        R,
        "15000.000000",
        "advanced",
        "How far away Pals are kept in sync",
        "From 5000 to 15000. Lower values can help a busy server.",
        5000,
        15000,
        unit="cm",
    ),
    Setting(
        "ItemContainerForceMarkDirtyInterval",
        R,
        ONE,
        "advanced",
        "How often open chests refresh",
        "",
        0,
        100000,
        unit="seconds",
    ),
    Setting("CoopPlayerMaxNum", N, "4", "advanced", "Most co-op players", "", 1, 1000, documented=False),
    _flag("bIsMultiplay", "advanced", "Multiplayer", False, documented=False),
    _flag("bUseAuth", "advanced", "Check player accounts", True, documented=False),
    Setting(
        "BanListURL",
        T,
        '"https://b.palworldgame.com/api/banlist.txt"',
        "advanced",
        "Shared ban list address",
        documented=False,
    ),
    _flag("bActiveUNKO", "advanced", "Pal droppings", False, documented=False),
    Setting("DropItemMaxNum_UNKO", N, "100", "advanced", "Most Pal droppings", "", 0, 1000000, documented=False),
    Setting(
        "BuildingNameDisplayCacheTTLSeconds",
        N,
        "60",
        "advanced",
        "Builder name refresh time",
        "",
        0,
        1000000,
        unit="seconds",
        documented=False,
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
        unit="seconds",
        documented=False,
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
        unit="seconds",
        documented=False,
    ),
    Setting(
        "MaxProductionReservationNum",
        N,
        "9999",
        "advanced",
        "Most items in a production queue",
        "",
        0,
        1000000,
        documented=False,
    ),
    Setting("MaxGuildsPerFrame", N, "10", "advanced", "Guilds processed at a time", "", 1, 100000, documented=False),
)

BY_KEY: Mapping[str, Setting] = {setting.key: setting for setting in SETTINGS}

SECRET_KEYS = frozenset(setting.key for setting in SETTINGS if setting.type is Type.SECRET)


class SettingError(ValueError):
    pass


def to_python(setting: Setting, raw: str) -> bool | int | float | str | list[str]:
    """Turn a raw value into something a control can show. Unusable values give the default."""
    raw = raw.strip()
    if setting.type is Type.BOOL:
        return raw.lower() in ("true", "1")
    if setting.type in (Type.INT, Type.RATE):
        try:
            number = float(raw)
            if not math.isfinite(number):
                raise ValueError
        except ValueError:
            number = float(setting.default)
        return round(number) if setting.type is Type.INT else number
    if setting.type in (Type.PLATFORMS, Type.LIST):
        inner = raw[1:-1] if raw.startswith("(") and raw.endswith(")") else raw
        return [name for part in inner.split(",") if (name := ini.unquote(part))]
    return ini.unquote(raw)


def to_raw(setting: Setting, value: object) -> str:
    """Check a value and write it the way the game expects."""
    if setting.type is Type.BOOL:
        return "True" if value else "False"
    if setting.type in (Type.INT, Type.RATE):
        number = float(value)  # type: ignore[arg-type]
        if not math.isfinite(number):
            raise SettingError(f"{setting.label} needs a number.")
        if setting.minimum is not None and number < setting.minimum:
            raise SettingError(f"{setting.label} cannot be lower than {setting.minimum:g}.")
        if setting.maximum is not None and number > setting.maximum:
            raise SettingError(f"{setting.label} cannot be higher than {setting.maximum:g}.")
        return str(round(number)) if setting.type is Type.INT else f"{number:.6f}"
    if setting.type is Type.CHOICE:
        # The game may add choices before this list learns them, so an unknown one is kept.
        text = str(value)
        if not text.replace("_", "").isalnum():
            raise SettingError(f"{setting.label} has an unusable value.")
        return text
    if setting.type is Type.PLATFORMS:
        names = [str(name) for name in value]  # type: ignore[attr-defined]
        if not names:
            raise SettingError("Choose at least one platform that can join.")
        return "(" + ",".join(names) + ")"
    if setting.type is Type.LIST:
        names = [str(name).strip() for name in value if str(name).strip()]  # type: ignore[attr-defined]
        for name in names:
            if not name.replace("_", "").isalnum():
                raise SettingError(f"{name!r} is not a technology ID.")
        return "(" + ",".join(f'"{name}"' for name in names) + ")" if names else ""
    try:
        return ini.quote(str(value))
    except ini.IniError as error:
        raise SettingError(f"{setting.label}: {error}") from error


def unknown(values: Mapping[str, str]) -> list[Setting]:
    """Settings a newer server has and this list does not, so an update never hides them."""
    found = []
    for key, raw in values.items():
        if key in BY_KEY:
            continue
        kind = T if raw.startswith('"') else B if raw.lower() in ("true", "false") else C
        if kind is C:
            with contextlib.suppress(ValueError):
                kind = R if "." in raw and math.isfinite(float(raw)) else N if math.isfinite(float(raw)) else C
        if kind is C and not raw.replace("_", "").isalnum():
            continue
        found.append(Setting(key, kind, raw, "advanced", key, "New in this version of the server.", documented=False))
    return found


def same(setting: Setting, left: str, right: str) -> bool:
    return to_python(setting, left) == to_python(setting, right)
