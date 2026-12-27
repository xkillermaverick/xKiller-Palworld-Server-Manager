"""What a language needs from the window: its letters, and the way it writes numbers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QLocale
from PySide6.QtGui import QFontDatabase

from ..core import language

if TYPE_CHECKING:
    from ..core.paths import AppPaths
    from ..core.settings import InterfaceSettings

_Writing = QFontDatabase.WritingSystem
# The letters that come with the app cover the languages that are not named here.
_LETTERS = {
    "ja": _Writing.Japanese,
    "ko": _Writing.Korean,
    "th": _Writing.Thai,
    "zh-Hans": _Writing.SimplifiedChinese,
    "zh-Hant": _Writing.TraditionalChinese,
}
# Qt asks for a country with these, and picks the right form of each Chinese character by it.
_QT = {"zh-Hans": "zh_CN", "zh-Hant": "zh_TW", "pt-BR": "pt_BR", "es-419": "es_MX"}


def speak(objChosen: InterfaceSettings, objPaths: AppPaths) -> None:
    """Uses the chosen language for everything that is shown from now on."""
    strCode = language.use(objChosen.strLanguage, objPaths.languages)
    QLocale.setDefault(QLocale(_QT.get(strCode, strCode)))


def missing_letters() -> str:
    """What to do when this computer cannot write the language of the window. Empty when it can."""
    enmLetters = _LETTERS.get(language.current())
    if enmLetters is None or QFontDatabase.families(enmLetters):
        return ""
    return "This computer has no letters for this language. On Linux, install the package fonts-noto-cjk or fonts-noto-core."
