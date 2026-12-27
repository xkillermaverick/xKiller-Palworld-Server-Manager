"""Ready-made and saved sets of world settings."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from . import catalog, ini
from .files import read_json, write_json

# Things that belong to one server and should not travel with a preset.
PERSONAL = frozenset(
    {
        "ServerName",
        "ServerDescription",
        "ServerPassword",
        "AdminPassword",
        "PublicIP",
        "PublicPort",
        "RESTAPIEnabled",
        "RESTAPIPort",
        "RCONEnabled",
        "RCONPort",
        "Region",
        "BanListURL",
        "bUseAuth",
        "LogFormatType",
    }
)


@dataclass(frozen=True, slots=True)
class Preset:
    name: str
    help: str
    values: Mapping[str, str]
    path: Path | None = None


def _values(**numbers: float | str | bool) -> dict[str, str]:
    return {key: catalog.to_raw(catalog.BY_KEY[key], value) for key, value in numbers.items()}


BUILT_IN: tuple[Preset, ...] = (
    Preset(
        "Standard",
        "Every setting back to the server's own defaults.",
        {setting.key: setting.default for setting in catalog.SETTINGS if setting.key not in PERSONAL},
    ),
    Preset(
        "Relaxed",
        "Faster levels and eggs, more items, and nothing lost on death.",
        _values(
            ExpRate=2,
            PalCaptureRate=1.5,
            PalEggDefaultHatchingTime=0.25,
            CollectionDropRate=2,
            EnemyDropItemRate=2,
            WorkSpeedRate=1.5,
            ItemWeightRate=0.5,
            PlayerDamageRateDefense=0.7,
            PlayerStomachDecreaceRate=0.5,
            PalStomachDecreaceRate=0.5,
            EquipmentDurabilityDamageRate=0.5,
            BuildObjectDeteriorationDamageRate=0,
            DeathPenalty="None",
        ),
    ),
    Preset(
        "Tough",
        "Slower levels, harder hits, and everything dropped on death.",
        _values(
            ExpRate=0.5,
            PalCaptureRate=0.8,
            CollectionDropRate=0.8,
            EnemyDropItemRate=0.8,
            PlayerDamageRateDefense=2,
            PlayerDamageRateAttack=0.8,
            PlayerStomachDecreaceRate=1.3,
            DeathPenalty="All",
        ),
    ),
    Preset(
        "PvP",
        "Pocketpair's recommended PvP rules. PvP on servers is still a trial feature.",
        _values(
            bIsPvP=True,
            bEnablePlayerToPlayerDamage=True,
            bEnableDefenseOtherGuildPlayer=True,
            bAllowEnhanceStat_Health=False,
            bAllowEnhanceStat_Attack=False,
            bEnableFastTravelOnlyBaseCamp=True,
            bExistPlayerAfterLogout=True,
            bIsStartLocationSelectByMap=True,
            bCanPickupOtherGuildDeathPenaltyDrop=True,
            DeathPenalty="All",
        ),
    ),
    Preset(
        "Smoother",
        "Fewer items left on the ground, Pals kept in sync over a shorter distance, and no second set of world copies.",
        _values(
            DropItemMaxNum=1500,
            DropItemAliveMaxHours=0.5,
            ServerReplicatePawnCullDistance=10000,
            bIsUseBackupSaveData=False,
        ),
    ),
)


def saved(folder: Path) -> list[Preset]:
    found = []
    for path in sorted(folder.glob("*.json")):
        raw = read_json(path)
        if isinstance(raw, dict) and isinstance(raw.get("settings"), dict):
            found.append(Preset(str(raw.get("name") or path.stem), "Saved by you.", known(raw["settings"]), path))
    return found


def known(values: Mapping[str, object]) -> dict[str, str]:
    """Keep only real settings, checked, and nothing personal to a server."""
    result = {}
    for key, raw in values.items():
        setting = catalog.BY_KEY.get(str(key))
        if setting is None or key in PERSONAL:
            continue
        try:
            result[setting.key] = catalog.to_raw(setting, catalog.to_python(setting, str(raw)))
        except catalog.SettingError:
            continue
    return result


def save(folder: Path, name: str, values: Mapping[str, str]) -> Path:
    name = name.strip()
    stem = re.sub(r"[^\w\- ]", "", name).strip()[:60]
    if not stem:
        raise ValueError("Give the preset a name.")
    path = folder / f"{stem}.json"
    write_json(path, {"name": name, "settings": known(values)})
    return path


def import_file(path: Path) -> dict[str, str]:
    """Read settings from a PalWorldSettings.ini or a preset file."""
    if path.suffix.lower() == ".json":
        raw = read_json(path)
        if not isinstance(raw, dict) or not isinstance(raw.get("settings"), dict):
            raise ValueError("That file is not a settings preset.")
        values = known(raw["settings"])
    else:
        text, _ = ini.read_text(path)
        values = known(ini.understand(text, catalog.BY_KEY).values)
    if not values:
        raise ValueError("No Palworld settings were found in that file.")
    return values
