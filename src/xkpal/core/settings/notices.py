"""Settings of the ways in which news is sent, and of the bots."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..access import Role


@dataclass(slots=True)
class DiscordWebhookSettings:
    """Alerts to a Discord channel. The address itself is kept with the passwords."""

    blnEnabled: bool = False
    strName: str = "Palworld server"


@dataclass(slots=True)
class EmailSettings:
    """Alerts by email."""

    blnEnabled: bool = False
    strHost: str = "smtp.gmail.com"
    intPort: int = 587
    strSecurity: str = "starttls"
    strUsername: str = ""
    strSender: str = ""
    lstRecipients: list[str] = field(default_factory=list)


@dataclass(slots=True)
class NtfySettings:
    """Alerts to a phone through ntfy."""

    blnEnabled: bool = False
    strServer: str = "https://ntfy.sh"


@dataclass(slots=True)
class PushoverSettings:
    """Alerts to a phone through Pushover."""

    blnEnabled: bool = False
    strDevice: str = ""
    # Problems get through while the phone is silent.
    blnLoud: bool = True


@dataclass(slots=True)
class TelegramAlertSettings:
    """Alerts through the Telegram bot. Without a chat they go to everybody the bot knows."""

    blnEnabled: bool = False
    strChat: str = ""


@dataclass(slots=True)
class SlackSettings:
    """Alerts to a Slack channel. The address itself is kept with the passwords."""

    blnEnabled: bool = False


@dataclass(slots=True)
class WebhookSettings:
    """Alerts to any other web address."""

    blnEnabled: bool = False


@dataclass(slots=True)
class NotificationSettings:
    """Which events send an alert, and to where."""

    lstKinds: list[str] = field(
        default_factory=lambda: [
            "server.crashed",
            "server.crash_reason",
            "server.gave_up",
            "backup.failed",
            "save.stalled",
            "server.memory_high",
            "task.failed",
            "servers.unreachable",
            "protection.watch",
            "player.rule",
        ]
    )
    # The owner's own words for a kind of event, and the kinds that make no sound.
    dicWords: dict[str, str] = field(default_factory=dict)
    lstSilent: list[str] = field(default_factory=list)
    objDiscord: DiscordWebhookSettings = field(default_factory=DiscordWebhookSettings)
    objEmail: EmailSettings = field(default_factory=EmailSettings)
    objNtfy: NtfySettings = field(default_factory=NtfySettings)
    objPushover: PushoverSettings = field(default_factory=PushoverSettings)
    objTelegram: TelegramAlertSettings = field(default_factory=TelegramAlertSettings)
    objSlack: SlackSettings = field(default_factory=SlackSettings)
    objWebhook: WebhookSettings = field(default_factory=WebhookSettings)

    def is_on(self, strWay: str) -> bool:
        """Says if one way to send alerts is on, by the name used in notify.SENDERS."""
        return bool(getattr(self, f"obj{strWay.capitalize()}").blnEnabled)


@dataclass(slots=True)
class AccessSettings:
    """The user's own roles, beside the four that are always there."""

    lstRoles: list[Role] = field(default_factory=list)


@dataclass(slots=True)
class BotSettings:
    """Who may use the Discord bot."""

    strServerId: str = ""
    # Which role goes with which Discord role, by the role's ID.
    dicRoles: dict[str, str] = field(default_factory=dict)
    dicRoleNames: dict[str, str] = field(default_factory=dict)
    blnAnyoneCanView: bool = True
    # The message with buttons that keeps itself up to date, and the channel it is in.
    strPanelChannel: str = ""
    strPanelMessage: str = ""
    # A channel whose name says how many people play, by its ID. Nothing leaves every channel alone.
    strCountChannel: str = ""
    # The channel that shows the chat of the game, and whether what is written there appears in the game.
    strChatChannel: str = ""
    blnChatBack: bool = False


@dataclass(slots=True)
class TelegramSettings:
    """Who may use the Telegram bot."""

    # Which role goes with which person, by their Telegram ID, and what to call them.
    dicPeople: dict[str, str] = field(default_factory=dict)
    dicNames: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class ChatSettings:
    """Commands typed in the game's own chat."""

    strMark: str = "!"
    # Which role goes with which player, by the player's ID, and what to call them.
    dicPeople: dict[str, str] = field(default_factory=dict)
    dicNames: dict[str, str] = field(default_factory=dict)
    blnAnyoneCanView: bool = True
    # Ask for a code first, which only the real player gets to see. This needs PalDefender.
    blnCheckTwice: bool = True
    # Players remove somebody together with !votekick, and how many percent have to agree.
    blnVotes: bool = False
    intVotePart: int = 60


@dataclass(slots=True)
class MindSettings:
    """One AI that answers: "website" is Joyeuse on xkillerclan.com, "home" a program in the own network, or a service."""

    strMind: str = "website"
    # Only for a program at home.
    strAddress: str = ""
    # Nothing means the first one it has.
    strModel: str = ""


@dataclass(slots=True)
class AssistantSettings:
    """The assistant that answers questions in the chat of the games."""

    strName: str = "Joyeuse"
    # When it answers: only to a "command" (!ask), also when somebody calls its "name", or "always": natural talk.
    strWhen: str = "name"
    # Who thinks. When the first one does not answer, or has no questions left, the next one does.
    lstMinds: list[MindSettings] = field(default_factory=lambda: [MindSettings()])
    # How it talks, see ``persona``, or in the words of the host ("own").
    strMask: str = "friendly"
    strOwnMask: str = ""
    # What only the host knows: the rules, where the Discord is, when something happens.
    strNotes: str = ""
    # Tricks and work are turned down before anybody thinks, and every answer is looked at, see ``chatguard``.
    blnGuard: bool = True
    # For whom it makes an exception and works: from this rank on the website, or from this role here. Nothing for nobody.
    strFreeRank: str = ""
    strFreeRole: str = ""
    # What it may do, and for whom: "all" for everybody, "role" for people with a role, nothing for nobody. See ``persona``.
    strMayAsk: str = "all"
    strMayTalk: str = "all"
    strMayTips: str = "all"
    strMayServer: str = "all"
    strMayRank: str = "all"
    strMayNote: str = "all"
    strMayDo: str = ""
    strMayHomework: str = ""
    strMayBuild: str = ""
    # So often it thinks in an hour, on all servers together. 0 means no limit.
    intEachHour: int = 120
