"""Ranks between accounts, access that ends on a date, and roles with names of one's own."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench
from test_site_server import PASSWORD, Open, opened  # noqa: F401
from xkpal.core import access
from xkpal.core.access import Role


def ids(objOpen: Open) -> dict[str, str]:
    """The ID of every account by its name."""
    return {objOne.strName: objOne.strId for objOne in objOpen.host.objPeople.everyone()}


def test_nobody_changes_somebody_of_the_same_rank(opened: Open) -> None:  # noqa: F811
    """Two founders cannot throw each other out, so one always stays. Everybody below can be changed."""
    opened.host.objPeople.add("The second", "owner", PASSWORD)
    objBrowser, dicIds = opened.browser("owner"), ids(opened)
    for strWhat, dicMore in (("remove", {}), ("role", {"role": "viewer"}), ("stop", {"stopped": True}), ("invite", {})):
        intStatus, dicSaid = objBrowser.ask("POST", f"/api/people/{strWhat}", {"id": dicIds["The second"], **dicMore})
        assert (intStatus, "at least as much as you" in dicSaid["problem"]) == (400, True), strWhat
    dicPeople = {dicOne["name"]: dicOne for dicOne in objBrowser.ask("GET", "/api/people")[1]["people"]}
    assert (dicPeople["The second"]["mine"], dicPeople["The admin"]["mine"]) == (False, True)
    assert objBrowser.ask("POST", "/api/people/role", {"id": dicIds["The admin"], "role": "viewer"})[0] == 200


def test_access_ends_on_a_date(opened: Open) -> None:  # noqa: F811
    """A page that is open closes then, signing in does not work any more, and a new date opens it again."""
    objBrowser, strId = opened.browser("owner"), ids(opened)["The moderator"]
    objHelper = opened.browser("moderator")

    def ends(dblAt: Any) -> tuple[int, dict[str, Any]]:
        """Sets the date."""
        return objBrowser.ask("POST", "/api/people/ends", {"id": strId, "ends": dblAt})

    assert ends(time.time() - 60) == (400, {"problem": "Choose a day that is still to come."})
    assert ends(time.time() + 3600)[0] == 200
    assert objHelper.ask("GET", "/api/me")[0] == 200
    (dicRow,) = [dicOne for dicOne in objBrowser.ask("GET", "/api/people")[1]["people"] if dicOne["id"] == strId]
    assert dicRow["ends"] > time.time() and not dicRow["ended"]
    opened.host.objPeople.find(strId).dblEnds = time.time() - 1
    assert objHelper.ask("GET", "/api/me")[0] == 401
    assert opened.browser().sign_in("The moderator")[0] == 403
    assert ends(0)[0] == 200
    assert opened.browser().sign_in("The moderator")[0] == 200


def test_roles_get_names_of_their_own(bench: Bench) -> None:
    """The rights of the four stay as they are, whatever the settings say about them."""
    lstOwn = [Role("admin", "Captain", ["people"]), Role("builder", "Builder", ["world"])]
    dicNames = {objRole.strId: objRole.strName for objRole in access.roles(lstOwn)}
    assert dicNames == {
        "viewer": "Watcher",
        "moderator": "Helper",
        "admin": "Captain",
        "owner": "Founder",
        "builder": "Builder",
    }
    assert access.rights("admin", lstOwn) == access.rights("admin", [])
    assert "people" not in access.rights("admin", lstOwn)


def test_renaming_in_the_window(bench: Bench, window, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The first four get a new name with one question. An empty one brings the usual one back."""
    from xkpal.ui.people import RoleLists
    from xkpal.ui.widgets import Ask

    lstTyped = ["Captain", ""]
    monkeypatch.setattr(Ask, "words", lambda *_tupAll, **_dicMore: lstTyped.pop(0))
    pnlRoles = RoleLists(window, lambda: None)
    pnlRoles._rename(access.BUILT_IN[2])
    lstOwn = bench.objEngine.settings.objAccess.lstRoles
    assert [(objRole.strId, objRole.strName) for objRole in lstOwn] == [("admin", "Captain")]
    pnlRoles._rename(access.BUILT_IN[2])
    assert lstOwn == []
