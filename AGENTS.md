# For whoever works on this next, person or bot

This is xKiller Outpost, until version 3.6 the xKiller Palworld Server Manager.

Read this first, then [docs/pending.md](docs/pending.md) (where the work stopped and what comes next), [docs/todo.md](docs/todo.md) (every open job) and [docs/code-guide.md](docs/code-guide.md) (what is where).

## What xKillerMaverick wants

- Work directly on `main`. No branches. Say in plain words what you did, also when you broke something.
- Every product is built and tested on GitHub. Look at the run after a push that matters, and repair what it finds.
- Call him xKillerMaverick. Short, plain answers. Tell him at once when something needs him.
- His words are ideas, not finished texts: understand them, put them well, and build all of it. No half measures.
- Everything he asks for goes on the list in `docs/pending.md` or `docs/todo.md`, so nothing is forgotten.
- It should look like Apple made it: calm, few words, one accent, no advertising badges, no control twice, whole lists visible at once.
- Every feature can be turned off. Updates never lose anything. The protection tells, it does not turn things off.
- Everything is free for people who play, except the commercial parts. A product key only unlocks those.
- Python stays the language, always with the newest versions of everything.
- MIT and Apache code may be used with credit in `THIRD-PARTY.md`. From GPL code and code without a license only the idea. No files of bought templates.
- Andrew1175's credit and his link stay.
- Never touch his other project, Command. Another bot looks after them and the website; what it needs to know is in [docs/website-activation.md](docs/website-activation.md).
- Nexus Mods only in the way they allow: [docs/nexus.md](docs/nexus.md).

## Before every commit

```
ruff check src tests tools --fix     # then look at what it removed
ruff format src tests tools
python tools/check_code.py           # names, explanations, and names one file takes from another
python tools/texts.py                # texts without a translation
python -m xkpal --self-test /tmp/try # opens every page, ends with 0
```

- Stage files by name and read `git diff --cached --stat`. A commit once took unfinished work along because of `git add -A`.
- `ruff --fix` once removed imports that another file needed, and 3.5.0 went out with a broken save editor. `tools/check_code.py` finds that now, and every test fails when a window reports an error while it is painted.
- Every variable has a prefix (`strName`, `intCount`, `blnReady`, `lstPlayers`, `dicSaid`, `pthFolder`, `objEngine`, `wgtLine`, `dtmDay`), and every function starts with a sentence. In JavaScript too.
- Every commit says `[skip ci]`. A whole run is started by hand after a big block of work, not after each piece (January 2, 2027: "You're wasting test builds"): `gh workflow run check.yml --ref main`. A few tests on one system: `gh workflow run chosen.yml -f system=windows-latest -f tests="tests/test_edit.py"`.

## Texts and languages

English sentences stand in the code and are the keys of `src/xkpal/assets/languages/*.json`. A new sentence needs all 16 languages, and `es-419` only where it differs from `es`. `python tools/texts.py` counts what is missing; `--tidy` removes what nobody uses. Technical words that stay English go into `tools/texts-in-english.json`. Gaps such as `{name}` stay as they are.

## Tests

- The window tests run without a screen: `QT_QPA_PLATFORM=offscreen PYTHONPATH=src python -m pytest tests/test_edit.py`.
- Tests with the stand-in server only run on Linux. The whole suite takes long, so GitHub splits it.
- Wait for something with `spin(lambda: …)` or `until(lambda: …)`, never for a fixed time.
- Real web programs are tested on GitHub, or here with `WEB_PROGRAMS=a/folder`. GitHub's Ubuntu brings MySQL, which the workflow swaps for MariaDB first.
- Saved worlds of other people never go into this repository.

## A release

1. `__version__` in `src/xkpal/__init__.py`, and the top of `src/xkpal/assets/changelog.txt`.
2. Checks green on Windows and Linux.
3. Tag `v1.2.3` and push it. When the last commit says `[skip ci]`, start it by hand: `gh workflow run build.yml --ref v1.2.3`.
4. The build tries every file and leaves a draft on the release page. The secret `UPDATE_SIGNER` signs the updates.
5. Write the notes, then `gh release edit v1.2.3 --draft=false --latest --notes-file notes.md`. The files of a published release cannot be changed any more, only its notes.
6. GitHub often has no free Mac. The release then lacks that file; say so in the notes.

The wiki is a repository of its own (`…-Manager.wiki.git`, branch `master`), with its pictures in `images`.
