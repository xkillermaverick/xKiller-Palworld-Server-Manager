"""Everybody whose work is used is named, with a license."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from xkpal.core import addons

HERE = Path(__file__).resolve().parent.parent
THANKS = (HERE / "THIRD-PARTY.md").read_text(encoding="utf-8")


def test_the_page_and_the_file_name_the_same_people() -> None:
    objAbout = pytest.importorskip("xkpal.ui.pages.about")
    for *_, strAddress in (*objAbout.TOOLS, *objAbout.PACKAGES, *(tupOne[:3] for tupOne in objAbout.PROJECTS)):
        assert strAddress.removeprefix("https://www.").removeprefix("https://") in THANKS or "python" in strAddress


def test_every_part_that_is_installed_is_named() -> None:
    dicProject = tomllib.loads((HERE / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    for strPart in dicProject["dependencies"]:
        strName = re.split(r"[<>=]", strPart)[0].removesuffix("-Essentials")
        assert strName in THANKS
    for strFile in dicProject["license-files"]:
        assert (HERE / strFile).is_file()


def test_every_tool_the_app_can_fetch_is_named() -> None:
    for objAddon in addons.ALL:
        assert f"github.com/{objAddon.strRepository}" in THANKS


def test_andrew_keeps_his_credit_and_his_beer() -> None:
    for strFile in ("README.md", "THIRD-PARTY.md", "src/xkpal/ui/pages/about.py"):
        strText = (HERE / strFile).read_text(encoding="utf-8")
        assert "Andrew1175" in strText and "buymeacoffee.com/thewisestguy" in strText
