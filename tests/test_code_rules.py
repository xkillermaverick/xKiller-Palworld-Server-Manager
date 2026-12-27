"""The house rules for the code itself, and the names in the saved files."""

import dataclasses
import importlib
import inspect
import json
import pkgutil
import sys
from pathlib import Path

from xkpal import core
from xkpal.core.files import plain_name
from xkpal.core.packages import Package
from xkpal.core.settings import SettingsStore

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import check_code


def test_every_name_has_a_prefix_and_everything_is_explained() -> None:
    assert [strWords for pthFile in check_code.files() for strWords in check_code.check(pthFile)] == []


def test_the_guide_lists_every_prefix() -> None:
    strGuide = (check_code.ROOT / "docs" / "code-guide.md").read_text(encoding="utf-8")
    assert [strPrefix for strPrefix in check_code.PREFIXES if f"- `{strPrefix}` " not in strGuide] == []


def test_a_missing_prefix_is_noticed() -> None:
    assert check_code.is_good("strName") and check_code.is_good("_intPlayers") and check_code.is_good("MAX_SIZE")
    assert not check_code.is_good("name") and not check_code.is_good("string") and not check_code.is_good("intplayers")


def test_saved_settings_keep_plain_names(tmp_path: Path) -> None:
    objStore = SettingsStore(tmp_path / "settings.json")
    objStore.objValue.objRestart.intWarnMinutes = 7
    objStore.save()
    dicSaved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert dicSaved["restart"]["warn_minutes"] == 7
    assert SettingsStore(tmp_path / "settings.json").objValue == objStore.objValue


def test_no_two_fields_are_saved_under_one_name() -> None:
    """A switch blnMods and a list lstMods would both be saved as "mods", and one of them would be lost."""
    lstDouble = []
    for objFound in pkgutil.walk_packages(core.__path__, "xkpal.core."):
        for typOne in vars(importlib.import_module(objFound.name)).values():
            if inspect.isclass(typOne) and dataclasses.is_dataclass(typOne) and typOne is not Package:
                lstNames = [plain_name(objField.name) for objField in dataclasses.fields(typOne)]
                if len(lstNames) != len(set(lstNames)):
                    lstDouble.append(typOne.__name__)
    assert lstDouble == []
