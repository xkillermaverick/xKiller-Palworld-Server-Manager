"""What reaches the players at once: messages, kicks, bans, saving and commands."""

from __future__ import annotations

import logging
import re
import time
from typing import TYPE_CHECKING

from .. import ownwork, rcon, text
from ..events import Kind
from ..rcon import RconError
from ..rest import MESSAGE_LIMIT, Player, RestError
from .jobs import Jobs

if TYPE_CHECKING:
    pass

logApp = logging.getLogger(__name__)


class Controls(Jobs):
    """What reaches the players at once: messages, kicks, bans, saving and commands."""

    def _lift_bans(self) -> None:
        """Removes bans whose time is up."""
        dicBans, dblNow = self.settings.dicTimedBans, time.time()
        for strUserId in [strUserId for strUserId, dblUntil in dicBans.items() if dblUntil <= dblNow]:
            try:
                self.unban(strUserId)
            except RestError:
                return

    def say(self, strMessage: str) -> None:
        """Sends a message to everyone in the game."""
        self.client().announce(strMessage)

    def tell(self, objPlayer: Player, strText: str) -> None:
        """Writes to one player alone when that is possible, otherwise everybody sees it."""
        objLine = self.private_line()
        if objLine is None:
            self.say(" / ".join(strText.splitlines())[:MESSAGE_LIMIT])
            return
        for strLine in strText.splitlines()[:8]:
            objLine.whisper(objPlayer.strUserId, strLine[:MESSAGE_LIMIT])

    def save_world(self) -> None:
        """Asks the server to save the world."""
        self.client().save()

    def kick(self, objPlayer: Player, strMessage: str = "", *, blnOurs: bool = False) -> None:
        """Removes a player, who may come back. Only words of this app are translated for them."""
        self.client().kick(objPlayer.strUserId, self.told(strMessage) if blnOurs else strMessage)
        self.announce_event(Kind.PLAYER_MODERATED, f"{objPlayer.strName} was kicked", strMessage)

    def ban(self, objPlayer: Player, strMessage: str = "", dblHours: float = 0, *, blnOurs: bool = False) -> None:
        """Bans a player, for a number of hours or for good when that is 0."""
        self.ban_id(objPlayer.strUserId, strMessage, dblHours, strName=objPlayer.strName, blnOurs=blnOurs)

    def ban_id(
        self, strUserId: str, strMessage: str = "", dblHours: float = 0, *, strName: str = "", blnOurs: bool = False
    ) -> None:
        """Works for people who are offline too. With hours, the ban is lifted by itself."""
        self.client().ban(strUserId, self.told(strMessage) if blnOurs else strMessage)
        if dblHours:
            self.settings.dicTimedBans[strUserId] = time.time() + dblHours * 3600
            self.objStore.save()
        elif self.settings.dicTimedBans.pop(strUserId, None) is not None:
            self.objStore.save()
        strDetail = f"For {text.duration(dblHours * 3600)}. {strMessage}".strip() if dblHours else strMessage
        self.announce_event(Kind.PLAYER_MODERATED, f"{strName or strUserId} was banned", strDetail)

    def run_command(self, strCommand: str) -> str:
        """A typed console command. The server must have RCON turned on."""
        objWorld = self._need()[2]
        dicValues = objWorld.raw(blnIncludeWaiting=False)
        if dicValues.get("RCONEnabled", "").strip().lower() != "true":
            raise RconError("Typed commands need RCON. Turn it on in World settings, then restart the server.")
        if (mchUnban := re.match(r"\s*/?unban\w*\s+(\S+)", strCommand, re.IGNORECASE)) is not None:
            ownwork.removed(f"ban:{mchUnban[1]}")
        # Only the first word: what follows can be a password.
        self.announce_event(Kind.COMMAND, f"Command {strCommand.split(maxsplit=1)[0] if strCommand.split() else ''}")
        return rcon.run(
            int(float(dicValues.get("RCONPort", "25575"))),
            objWorld.connection().strPassword,
            strCommand,
            blnBase64=self.objGuard is not None and self.objGuard.installed and self.objGuard.value("RCONbase64"),
        )

    def unban(self, strUserId: str) -> None:
        """Removes a ban."""
        ownwork.removed(f"ban:{strUserId}")
        self.client().unban(strUserId)
        if self.settings.dicTimedBans.pop(strUserId, None) is not None:
            self.objStore.save()
        self.announce_event(Kind.PLAYER_MODERATED, "Ban removed", strUserId)

    def banned(self) -> list[str]:
        """The players in the server's own ban list. After the ID, the server writes its own number for the player."""
        if self.objLayout is None:
            return []
        try:
            lstLines = self.objLayout.ban_list.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            return []
        return [strId for strLine in lstLines if (strId := strLine.partition(",")[0].strip())]
