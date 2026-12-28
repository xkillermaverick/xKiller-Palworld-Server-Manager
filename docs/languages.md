# Languages

The app and the control panel speak every language Palworld itself speaks: English, German, Spanish, Latin American Spanish, French, Indonesian, Italian, Japanese, Korean, Polish, Brazilian Portuguese, Russian, Thai, Turkish, Vietnamese, Simplified Chinese and Traditional Chinese. The app starts in the language of the computer. You change it under App settings, Language. On the control panel everybody chooses for themselves, on the sign-in page or under Your account.

The translations were made by a machine and have not been read by native speakers yet. If something sounds wrong, it probably is, and putting it right is easy.

## Putting a word right on your own computer

1. Choose your language under App settings.
2. Press "Put a translation right". A folder opens with a file such as `de.json`. It starts with two texts as an example.
3. Add a line for each text you want to change: the English text on the left, your words on the right. Every text is in `src/xkpal/assets/languages`. Save the file.
4. Open the app again.

Your words count before the ones of the app, on the control panel too, and no update touches them. You can delete every line you did not change. A file with a mistake in it is left out, and the log says so.

A line looks like this:

```json
"Backed up {count} files": "{count} Dateien gesichert",
```

The English on the left stays as it is. Words in curly brackets are gaps that the app fills in. Every gap has to be on the right side too, but it may stand somewhere else.

## Putting a word right for everybody

Change the same line in `src/xkpal/assets/languages` and send a pull request, or open an issue with the English text and the better one. `es-419.json` and `zh-Hant.json` are files of their own. Latin American Spanish only has the texts that differ from Spanish.

## Adding a language

1. Add its code and its own name to `NAMES` in `src/xkpal/core/language.py` and in `src/xkpal/assets/site/speech.js`. When Qt has a file for it, add that to `QT_WORDS` in `tools/build_app.py`. It holds the words of the file window.
2. Run `python tools/texts.py --missing xx`. It lists every text that still needs a translation.
3. Put the translations in a file and run `python tools/texts.py --add xx file.json`. It refuses a text with a missing gap.
4. Add the special lines that begin with `@`. They say how the language writes times, days and numbers. Look at `de.json` for all of them. `ja.json` has three more: `@comma` and `@colon` for a language with its own comma and colon, and an empty `@space` for one that puts no space between sentences.
5. Run the tests. `tests/test_language.py` fails when a text is missing or cannot be found again in a finished sentence.

## How it works

The code is written in English, and the English text is also the key. A text is translated at the last moment, when it is put on the screen, so everything behind the window works the same in every language. `core/language.py` finds a finished sentence such as "Backed up 14 files" again by its pattern. `assets/site/speech.js` follows the same rules in the browser, and a test compares the two.

Some Korean endings depend on the last sound of the word before them. When that word stands in a gap, write both forms, as in `{name}을(를)`. The app picks the right one when the sentence is finished. It knows 을(를), 이(가), 은(는), 과(와), (으)로 and (이).

## What stays in English

- The log, the event log file, problem reports and everything typed in a terminal, so that anybody can help.
- What Palworld, Steam, Windows, mods and players write.
- Messages the app sends into the game, to Discord, to Telegram and to phones. A language of their own for those is on the to-do list.
