"""The page Help: what is wrong with the server, the repairs, and the questions for the owner."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ... import helpdesk
from ...events import Kind
from ...files import to_row
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def _staff(objCaller: Caller) -> bool:
    """Says if somebody answers questions instead of asking them. No customer ever gets this right."""
    return objCaller.objPerson.may("people")


def _who(objCaller: Caller) -> str:
    """Whose questions somebody can read. Empty means all of them."""
    return "" if _staff(objCaller) else objCaller.objMember.strId


def look(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> list[dict[str, Any]]:
    """What is wrong now."""
    return [to_row(objOne) for objOne in helpdesk.for_person(helpdesk.look(objHost.objEngine), objCaller.objPerson)]


def fix(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Repairs one of these."""
    return {"said": helpdesk.repair(objHost.objEngine, objCaller.objPerson, text_of(dicAsked, "id", 120))}


def questions(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """The questions, for who asked them or for who answers."""
    lstRows = [
        {
            "id": objOne.strId,
            "name": objOne.strName,
            "at": objOne.dblAt,
            "found": objOne.lstFound,
            "facts": objOne.dicFacts,
            "said": objOne.lstSaid,
            "closed": objOne.blnClosed,
            "waiting": objOne.waiting,
        }
        for objOne in objHost.objHelp.of(_who(objCaller))[:100]
    ]
    return {"staff": _staff(objCaller), "questions": lstRows}


def ask(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Sends a question with all the facts. The server is looked at again, so that nobody has to believe the page."""
    objEngine, strName = objHost.objEngine, objCaller.objMember.strName
    lstFound = helpdesk.for_person(helpdesk.look(objEngine), objCaller.objPerson)
    strText = text_of(dicAsked, "words", helpdesk.LONGEST)
    objHost.objHelp.ask(objCaller.objMember.strId, strName, strText, lstFound, helpdesk.facts(objEngine))
    objHost.note(objCaller, f"{strName} asks for help", strText[:300], Kind.QUESTION)


def reply(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Adds an answer, from either side."""
    strText, strName = text_of(dicAsked, "words", helpdesk.LONGEST), objCaller.objMember.strName
    objHost.objHelp.say(text_of(dicAsked, "id", 40), _who(objCaller), strName, strText)
    if not _staff(objCaller):
        objHost.note(objCaller, f"{strName} asks for help", strText[:300], Kind.QUESTION)


def close(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Ends a question."""
    objHost.objHelp.close(text_of(dicAsked, "id", 40), _who(objCaller))


ROUTES = (
    Route("GET", "/api/help", questions, "view", "help"),
    Route("GET", "/api/help/look", look, "view", "help"),
    Route("POST", "/api/help/fix", fix, "view", "help"),
    Route("POST", "/api/help/ask", ask, "view", "help"),
    Route("POST", "/api/help/say", reply, "view", "help"),
    Route("POST", "/api/help/close", close, "view", "help"),
)
