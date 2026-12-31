"""The languages: that every text has its translation, and that it is found again in the finished sentence."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from xkpal.core import language, settingnames, text
from xkpal.core.language import NAMES, Language
from xkpal.core.settings import AppSettings, to_dict

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))

import texts as finder  # noqa: E402

GAP = re.compile(r"\{([a-z][a-z0-9_]*)\}")
LANGUAGES = [strCode for strCode in NAMES if strCode != language.ENGLISH]


@pytest.fixture(scope="module")
def order() -> list[str]:
    """Every text of the app. Reading all the code takes a moment, so it is done once."""
    return finder.in_order()


@pytest.fixture(autouse=True)
def english_afterwards():
    """No test leaves another language behind for the next one."""
    yield
    language.use(language.ENGLISH)


def of(strCode: str) -> Language:
    """A language from the app's own files."""
    return Language.of(strCode, language.texts(strCode))


def filled(strEnglish: str, strShown: str) -> tuple[str, str]:
    """A sentence and its translation with the same things in their gaps."""
    dicInside = {
        strName: f"{'7' if strName.startswith(('duration', 'count')) else ''}Xq{intAt}"
        for intAt, strName in enumerate(dict.fromkeys(GAP.findall(strEnglish)))
    }

    def put(strText: str) -> str:
        """Fills one of the two."""
        return GAP.sub(lambda mchGap: dicInside[mchGap[1]], strText)

    return put(strEnglish), put(strShown)


@pytest.mark.parametrize("strCode", LANGUAGES)
def test_every_text_has_its_translation(strCode: str, order: list[str]) -> None:
    """Whoever adds a text to the app also gives it to the languages. tools/texts.py shows which ones are missing."""
    assert finder.missing(strCode, order) == []


@pytest.mark.parametrize("strCode", LANGUAGES)
def test_a_file_is_in_order(strCode: str, order: list[str]) -> None:
    """No gap that would stay empty, and nothing the app does not say any more."""
    dicTexts = finder.read(strCode)
    assert finder.wrong(dicTexts) == []
    assert [strKey for strKey in dicTexts if not strKey.startswith("@") and strKey not in set(order)] == []
    dicAll = language.texts(strCode)
    assert dicAll["@lengths"].count("{n}") == 4
    assert {"@space", "@stop", "@day", "@weekday", "@thousands", "@decimal"} <= set(dicAll)


@pytest.mark.parametrize("strCode", LANGUAGES)
def test_every_text_is_found_again(strCode: str) -> None:
    """Two sentences that look the same with something in their gaps would take each other's translation."""
    objLanguage = of(strCode)
    for strEnglish, strShown in language.texts(strCode).items():
        if not strEnglish.startswith("@"):
            strAsked, strWanted = filled(strEnglish, strShown)
            if strCode == "ko":
                strWanted = language.with_endings(strWanted)
            assert objLanguage.shown(strAsked) == strWanted, strEnglish


def _panel_says(strCode: str, lstAsked: list[str]) -> list[str]:
    """What the control panel's own code makes of these texts."""
    strSite = (HERE.parent / "src/xkpal/assets/site/speech.js").read_text(encoding="utf-8")
    prcNode = subprocess.run(
        ["node", str(HERE / "speech_check.mjs"), strCode],
        input=json.dumps({"site": strSite, "texts": language.texts(strCode), "questions": lstAsked}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=True,
    )
    return json.loads(prcNode.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="Needs Node")
@pytest.mark.parametrize("strCode", LANGUAGES)
def test_the_site_says_the_same(strCode: str) -> None:
    """The site has the same rules in its own code. Both have to give the same answers."""
    objLanguage, dicTexts = of(strCode), language.texts(strCode)
    lstAsked = [filled(strEnglish, strEnglish)[0] for strEnglish in dicTexts if not strEnglish.startswith("@")]
    lstAsked += ["2 hours 5 minutes", "12 minutes left", "Maverick left", "Start server. Players", "Nobody ever wrote this."]
    lstAsked += [
        "Players, Start server, Something new",
        "6 of 32 players, day 41, Palworld 1.0.0",
        "Alerts: Discord. Off → On",
        "Discord: Off",
        "App settings: Language",
        "Maverick left. Something new: Players",
        "This computer may go to sleep. The system did not let the app keep it awake. Change its sleep settings.",
        "Something new. A USB drive or a synced folder is safer.",
        # One word with two meanings. The bar and what stands behind it are for the translations only.
        "Dark¦element",
        "Unknown¦element",
    ]
    # Words before a Korean ending: after a consonant, a vowel, a number, Latin letters and a closing quote.
    lstAsked += [
        f"{strName} joined" for strName in ("강철", "지우", "Steam", "Discord", "Linux", "Player 7", "AMP", "Zoë", "김")
    ]
    lstSaid = _panel_says(strCode, lstAsked)
    assert [
        (strAsked, strSaid)
        for strAsked, strSaid in zip(lstAsked, lstSaid, strict=True)
        if strSaid != objLanguage.shown(strAsked)
    ] == []


@pytest.mark.skipif(shutil.which("node") is None, reason="Needs Node")
def test_the_panel_knows_its_own_dates() -> None:
    """A browser writes a moment with full stops in some languages. The sentence around it is translated all the same."""
    for strCode, strWhen, strSaid in (
        ("de", "31.12.2026, 12:44", "Die Sicherung vom 31.12.2026, 12:44 ist vollständig."),
        ("ru", "31 дек.\u00a02026 г., 12:44", "Копия от 31 дек.\u00a02026 г., 12:44 полная."),
    ):
        assert _panel_says(strCode, [f"The backup from {strWhen} is complete."]) == [strSaid]


def test_the_site_offers_the_same_languages() -> None:
    """The list in the site's code is the list of the app."""
    strSite = (HERE.parent / "src/xkpal/assets/site/speech.js").read_text(encoding="utf-8")
    strList = strSite.partition("NAMES = {")[2].partition("};")[0]
    assert dict(re.findall(r'^\s*"?([\w-]+)"?: "(.+)",$', strList, re.MULTILINE)) == NAMES


def test_dates_times_and_numbers() -> None:
    """They are written the way people of the language write them."""
    objGerman = of("de")
    assert objGerman.shown("3:05 PM") == "15:05"
    assert objGerman.shown("12:30 AM") == "00:30"
    assert objGerman.shown("Thursday, Dec 3") == "Donnerstag, 3. Dez."
    assert objGerman.shown("today 3:05 PM") == "heute 15:05"
    assert objGerman.shown(text.duration(7500)) == "2 Std. 5 Min."
    assert objGerman.shown("1.5 GB") == "1,5 GB"
    assert objGerman.shown("12,345") == "12.345"
    assert of("es-419").shown("1.5 GB") == "1.5 GB"
    assert of("ja").shown("Dec 3") == "12月3日"


def test_a_unit_stands_where_it_belongs(tmp_path: Path) -> None:
    """Japanese, Chinese and Korean put no space before a unit, but do before one with Latin letters."""
    for strCode, strShown in (("ja", "分"), ("ko", "분"), ("zh-Hans", "分钟"), ("de", " Minuten"), ("en", " minutes")):
        language.use(strCode, tmp_path)
        assert language.unit("minutes") == strShown
    language.use("ja", tmp_path)
    assert language.unit("fps") == " fps"


def test_a_sentence_is_put_together() -> None:
    """Several sentences in a row, and lists, are translated piece by piece. What is not known stays as it was."""
    objGerman = of("de")
    strStart, strPlayers = objGerman.shown("Start server"), objGerman.shown("Players")
    assert objGerman.shown("Start server\nPlayers") == f"{strStart}\n{strPlayers}"
    assert objGerman.shown("Start server · Something new") == f"{strStart} · Something new"
    assert objGerman.shown("Something new") == "Something new"
    # An explanation of two sentences stands in the file as one text, and is shown behind a title.
    strTitle, strMore = (
        "This computer may go to sleep",
        "The system did not let the app keep it awake. Change its sleep settings.",
    )
    assert objGerman.shown(f"{strTitle}. {strMore}") == f"{objGerman.shown(strTitle)}. {objGerman.shown(strMore)}"
    # The code adds this one to another sentence, so it stands in the file with a space before it.
    assert objGerman.shown("Start server. A USB drive or a synced folder is safer.").endswith("Ordner ist sicherer.")
    # Japanese has no space between sentences.
    objJapanese = of("ja")
    strFirst, strNext = objJapanese.shown("Nobody is banned."), objJapanese.shown("Try again.")
    assert objJapanese.shown("Nobody is banned. Try again.") == strFirst + strNext
    assert objGerman.shown("") == ""


def test_a_name_stays_a_name() -> None:
    """A player may be called Players, or have a name that is a word of the app."""
    assert of("de").shown("Players left") == "Players ist gegangen"
    assert "Maverick" in of("ja").shown("Maverick left")
    assert of("de").shown("12 minutes left") == "noch 12 Min."


@pytest.mark.parametrize(
    ("strAsked", "strCode"),
    [
        *[("de_AT.UTF-8", "de"), ("de", "de"), ("en_US", "en"), ("nl_NL", "en"), ("C", "en"), ("", "en")],
        *[("es_ES", "es"), ("es", "es"), ("es_MX", "es-419"), ("es-419", "es-419"), ("pt_PT", "pt-BR")],
        *[("zh_CN", "zh-Hans"), ("zh_TW", "zh-Hant"), ("zh-Hant-HK", "zh-Hant"), ("zh", "zh-Hans"), ("fr_CA", "fr")],
    ],
)
def test_the_language_of_the_computer(strAsked: str, strCode: str) -> None:
    """The closest one is taken, and English when there is none."""
    assert language.fitting(strAsked) == strCode


def test_own_words_win(tmp_path: Path) -> None:
    """Somebody who knows a better word writes it into a file of their own, which no update touches."""
    pthOwn = language.own_file("de", tmp_path)
    dicOwn = json.loads(pthOwn.read_text(encoding="utf-8"))
    assert dicOwn["Players"] == of("de").shown("Players")
    pthOwn.write_text(json.dumps({"Players": "Zocker"}), encoding="utf-8")
    assert language.use("de", tmp_path) == "de"
    assert language.shown("Players") == "Zocker"
    assert language.shown("Start server") == of("de").shown("Start server")
    # A second look does not write over it.
    assert language.own_file("de", tmp_path).read_text(encoding="utf-8") == '{"Players": "Zocker"}'


def test_a_broken_file_does_no_harm(tmp_path: Path) -> None:
    """A mistake in somebody's own file costs only their own words."""
    (tmp_path / "de.json").write_text("{ not finished", encoding="utf-8")
    language.use("de", tmp_path)
    assert language.shown("Players") == of("de").shown("Players")
    (tmp_path / "de.json").write_text('{"Players": 5, "Save": ""}', encoding="utf-8")
    language.use("de", tmp_path)
    assert language.shown("Players") == of("de").shown("Players")
    assert language.shown("Save") == of("de").shown("Save")


def test_the_finder_reads_code(tmp_path: Path) -> None:
    """Sentences with something in them get gaps with names, and commands are left out."""
    objFinder = finder.Finder()
    objFinder.visit(
        finder.ast.parse(
            'def a():\n    """Not this."""\n    say(f"Backed up {intCount} files")\n    run("--flag", "a/b.txt")\n'
        )
    )
    assert objFinder.lstFound == ["Backed up {count} files"]


def test_the_finder_reads_the_site() -> None:
    """Texts inside the code of another text are found, and a pattern with a quote mark in it confuses nothing."""
    objFinder = finder.SiteFinder(
        "// It's a remark.\n"
        'const strWord = strRaw.replace(/["`]/g, "");\n'
        'say(`${strName}, ${blnHere ? "this browser" : `${intDays} days ago`}`, intAll / 2, "At the end");\n'
    )
    objFinder.read()
    assert objFinder.lstFound == ["", "{name}, {here}", "this browser", "{days} days ago", "At the end"]


def test_korean_words_get_the_ending_that_fits() -> None:
    """Both forms stand in the file. Only the one that fits what stands before it is shown."""
    for strBoth, strOne in {
        "강철이(가)": "강철이",
        "서버은(는)": "서버는",
        "서울(으)로": "서울로",
        "7(으)로": "7로",
        "6(으)로": "6으로",
        "Steam을(를)": "Steam을",
        "Discord을(를)": "Discord를",
        "Linux과(와)": "Linux와",
        "“지우”이(가)": "“지우”가",
        "Bob(이)라는": "Bob이라는",
        "ボブ이(가)": "ボブ이(가)",
    }.items():
        objKorean = language.Language("ko", {strBoth: strBoth})
        assert objKorean.shown(strBoth) == strOne


def test_lists_and_colons_have_the_signs_of_the_language() -> None:
    """Japanese and Chinese have a comma and a colon of their own, also after a name that nobody translates."""
    objJapanese, objGerman = of("ja"), of("de")
    strPlayers, strStart = objJapanese.shown("Players"), objJapanese.shown("Start server")
    assert objJapanese.shown("Players, Start server") == f"{strPlayers}、{strStart}"
    assert objJapanese.shown("Discord: Players") == f"Discord：{strPlayers}"
    assert objJapanese.shown("Dec 3, 3:05 PM") == "12月3日 15:05"
    assert objJapanese.shown("3 hours 21 minutes") == "3時間21分"
    assert objJapanese.shown("Alerts: Discord. Off → On") == "通知：Discord。オフ → オン"
    assert of("ru").shown("6 of 32 players, day 41") == "Игроков: 6 из 32, день 41"
    assert objGerman.shown("Dec 3, 3:05 PM") == "3. Dez., 15:05"


@pytest.mark.parametrize("strCode", ["ja", "zh-Hans", "zh-Hant"])
def test_no_latin_signs_between_the_characters(strCode: str) -> None:
    """A colon, comma or question mark after a character is the wide one, never the narrow one of English."""
    rgxNarrow = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff][:,?](?!//)")
    assert [strShown for strKey, strShown in language.texts(strCode).items() if rgxNarrow.search(strShown)] == []
    if strCode == "ja":
        # Japanese puts no space around a value or a word in Latin letters. Commands and names after a noun keep theirs.
        rgxSpace = re.compile(r"\} [\u3040-\u30ff\u4e00-\u9fff]")
        assert [strShown for strShown in language.texts(strCode).values() if rgxSpace.search(strShown)] == []


def test_a_changed_setting_has_the_name_from_its_page() -> None:
    """The event log never shows what a setting is called in the file, and every name belongs to a real setting."""
    dicSaved = to_dict(AppSettings())

    def has(strPath: str) -> bool:
        varInside: object = dicSaved
        for strStep in strPath.split("."):
            if not isinstance(varInside, dict) or strStep not in varInside:
                return False
            varInside = varInside[strStep]
        return True

    assert [strPath for strPath in (*settingnames.NAMES, *settingnames.AREAS) if not has(strPath)] == []
    assert settingnames.name_of("interface.language") == "App settings: Language"
    assert settingnames.name_of("notifications.ntfy.enabled") == "Alerts: ntfy"
    assert settingnames.value_of("interface.language", "ja") == "日本語"
    assert settingnames.value_of("site.reach", "home") == "This network"
    assert settingnames.value_of("site.reach", "") == "Nothing"
    assert of("de").shown("Off → On") == "Aus → Ein"
    assert of("ja").shown("Alerts: ntfy") == "通知：ntfy"


def test_a_word_with_two_meanings() -> None:
    """The darkness of a Pal is another word than a dark window in many languages. The mark between them is never seen."""
    assert language.shown("Dark¦element") == "Dark"
    language.use("de")
    assert language.shown("Dark") == "Dunkel"
    assert language.shown("Dark¦element") == "Dunkelheit"
    assert "¦" not in language.shown("Nobody translated this¦word")


def test_what_a_player_did_is_told_with_any_name() -> None:
    """A name of two words is no reason to stay English, and a shortened word takes no second full stop."""
    strSaid = language.told("Bad Gremlin has a name that is not wanted here. Please stop.", "de")
    assert strSaid == "Bad Gremlin hat einen Namen, der hier nicht erwünscht ist. Bitte hör auf."
    assert language.told("The next restart is today 10:43 AM, in 2 hours.", "de").endswith("in 2 Std.")
    assert language.told("Ann reached level 20.", "de") == "Ann hat Level 20 erreicht."
    assert language.told("Server restarting in 5 minutes", "fr") == "Le serveur redémarre dans 5 min"
