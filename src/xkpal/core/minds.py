"""Who can think for the assistant. How each of them is asked stands in ``thinking``."""

from __future__ import annotations

from dataclasses import dataclass

WEBSITE, HOME = "website", "home"


@dataclass(frozen=True, slots=True)
class Mind:
    """A service that answers for a key of the host."""

    strId: str
    strName: str
    strUrl: str
    # Where somebody gets the key.
    strPage: str

    @property
    def secret(self) -> str:
        """The name of the saved key."""
        return f"ai_{self.strId}"


MINDS = (
    Mind("claude", "Claude", "https://api.anthropic.com/v1", "https://platform.claude.com/"),
    Mind("chatgpt", "ChatGPT", "https://api.openai.com/v1", "https://platform.openai.com/"),
    Mind(
        "gemini",
        "Gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "https://aistudio.google.com/",
    ),
    Mind("grok", "Grok", "https://api.x.ai/v1", "https://console.x.ai/"),
    Mind("mistral", "Mistral", "https://api.mistral.ai/v1", "https://console.mistral.ai/"),
    Mind("deepseek", "DeepSeek", "https://api.deepseek.com", "https://platform.deepseek.com/"),
    Mind("groq", "Groq", "https://api.groq.com/openai/v1", "https://console.groq.com/"),
    Mind("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", "https://openrouter.ai/"),
)
BY_ID = {objMind.strId: objMind for objMind in MINDS}
# What people read for each of them.
NAMES = {
    WEBSITE: "Joyeuse, xkillerclan.com",
    HOME: "An AI program at home",
    **{objMind.strId: f"{objMind.strName}, your key" for objMind in MINDS},
}
