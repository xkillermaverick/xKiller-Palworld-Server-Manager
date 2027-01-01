"""The world settings: which of them the installed version of the server understands."""

from __future__ import annotations

from pathlib import Path

from xkpal.core import catalog, ini
from xkpal.core.layout import ServerLayout
from xkpal.core.worldconfig import WorldConfig


def test_an_older_version_does_not_offer_what_it_does_not_know(tmp_path: Path) -> None:
    """Unless it stands in the file already, or the example file of the server is not a whole list."""
    objLayout = ServerLayout(tmp_path)
    objWorld = WorldConfig(objLayout, tmp_path / "waiting.json")
    dicAll = {objOne.strKey: objOne.strDefault for objOne in catalog.SETTINGS}
    strNewest = list(dicAll)[-1]

    def shown() -> set[str]:
        """What the page offers."""
        return {objOne.strKey for objOne in objWorld.settings()}

    assert shown() == set(dicAll)
    dicOld = {strKey: strRaw for strKey, strRaw in dicAll.items() if strKey != strNewest}
    objLayout.default_world_settings.write_text(ini.render(dicOld))
    assert shown() == set(dicOld)
    objLayout.world_settings.parent.mkdir(parents=True)
    objLayout.world_settings.write_text(ini.render({strNewest: dicAll[strNewest], "BrandNew": "5"}))
    assert shown() == {*dicAll, "BrandNew"}
    objLayout.world_settings.unlink()
    objLayout.default_world_settings.write_text(ini.render({"ExpRate": "1.0"}))
    assert shown() == set(dicAll)
