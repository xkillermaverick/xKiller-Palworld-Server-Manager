"""The files for other people's panels: every name in them has to be one the app knows."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from xkpal.core.service.firststart import _OTHERS, ACCEPT, CHOICES

PANELS = Path(__file__).parent.parent / "packaging" / "panels"
KNOWN = {*CHOICES, *_OTHERS, ACCEPT}


def test_the_egg_speaks_the_language_of_the_app() -> None:
    """The choices, the line that says it runs, and how it ends."""
    dicEgg = json.loads((PANELS / "pterodactyl.json").read_text("utf-8"))
    setNames = set(re.findall(r"XKPAL_\w+", dicEgg["startup"])) | {dicOne["env_variable"] for dicOne in dicEgg["variables"]}
    assert setNames <= KNOWN and ACCEPT in setNames
    strSaid = json.loads(dicEgg["config"]["startup"])["done"]
    assert strSaid in (PANELS.parent.parent / "src/xkpal/core/service/firststart.py").read_text("utf-8")
    assert dicEgg["config"]["stop"] == "^C"


def test_the_template_for_amp_fits_together() -> None:
    """Every file it names is there, and every port and field it uses."""
    pthFolder = PANELS / "amp"
    dicMain = dict(
        strLine.split("=", 1) for strLine in (pthFolder / "xkiller-outpost.kvp").read_text("utf-8").splitlines() if strLine
    )
    for strName in re.findall(r"xkiller-outpost\w+\.json", "\n".join(dicMain.values())):
        json.loads((pthFolder / strName).read_text("utf-8"))
    dicWords = json.loads(dicMain["App.EnvironmentVariables"])
    assert set(dicWords) <= KNOWN
    setPorts = {dicOne["Ref"] for dicOne in json.loads((pthFolder / "xkiller-outpostports.json").read_text("utf-8"))}
    setFields = {dicOne["FieldName"] for dicOne in json.loads((pthFolder / "xkiller-outpostconfig.json").read_text("utf-8"))}
    setUsed = set(re.findall(r"{{(\$?\w+)}}", "".join(dicWords.values())))
    assert setUsed == {f"${strPort}" for strPort in setPorts} | setFields | {"$FullRootDir"}


@pytest.mark.skipif(os.name == "nt" or not shutil.which("bash"), reason="needs bash, and Windows only has a stand-in for it")
def test_the_scripts_can_be_read() -> None:
    """Nothing is fetched here. Only bash looks if it understands them."""
    dicEgg = json.loads((PANELS / "pterodactyl.json").read_text("utf-8"))
    [dicStep] = json.loads((PANELS / "amp" / "xkiller-outpostupdates.json").read_text("utf-8"))
    for strScript in (dicEgg["scripts"]["installation"]["script"], dicStep["UpdateSourceArgs"][4:-1]):
        subprocess.run(["bash", "-n"], input=strScript, text=True, check=True, timeout=30)
