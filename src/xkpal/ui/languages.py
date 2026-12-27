"""What a language needs from the window: its letters, the way it writes numbers, and the words Qt brings along."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator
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

# What the menu of a text field offers. Qt writes these with a mark for the keyboard and with more capitals.
_MENU = {strWord.lower(): strWord for strWord in ("Undo", "Redo", "Cut", "Copy", "Paste", "Delete", "Select all")}


class _Words(QTranslator):
    """The menu of a text field in the words of this app, because Qt does not know every language."""

    def isEmpty(self) -> bool:
        """Says that there is something in it. Qt would not ask otherwise."""
        return False

    def translate(self, _strPlace: str, strText: str, _strMeant: str = "", _intCount: int = -1) -> str | None:
        """Gives the word for one of the menu's texts, and nothing for all others."""
        strWord = _MENU.get(strText.replace("&", "").lower())
        return language.shown(strWord) if strWord else None


# The two that are in use now: Qt's own file for its dialogs, and the menu.
_lstUsed: list[QTranslator] = []


def _teach_qt(strCode: str) -> None:
    """Lets Qt's own dialogs and menus speak the language too."""
    while _lstUsed:
        QCoreApplication.removeTranslator(_lstUsed.pop())
    if strCode == language.ENGLISH:
        return
    objDialogs, strFolder = QTranslator(), QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    strName = _QT.get(strCode, strCode)
    if objDialogs.load(f"qtbase_{strName}", strFolder):
        _lstUsed.append(objDialogs)
    # The last one is asked first.
    _lstUsed.append(_Words())
    for objWords in _lstUsed:
        QCoreApplication.installTranslator(objWords)


def speak(objChosen: InterfaceSettings, objPaths: AppPaths) -> None:
    """Uses the chosen language for everything that is shown from now on."""
    strCode = language.use(objChosen.strLanguage, objPaths.languages)
    QLocale.setDefault(QLocale(_QT.get(strCode, strCode)))
    _teach_qt(strCode)


def missing_letters() -> str:
    """What to do when this computer cannot write the language of the window. Empty when it can."""
    enmLetters = _LETTERS.get(language.current())
    if enmLetters is None or QFontDatabase.families(enmLetters):
        return ""
    return "This computer has no letters for this language. On Linux, install the package fonts-noto-cjk or fonts-noto-core."
