# Helping out

Thank you. Bugs, ideas, translations and code are all welcome.

- **A bug or an idea:** [open an issue](https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager/issues/new/choose).
- **A question:** ask in [Discussions](https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager/discussions).
- **A security problem:** [tell us in private](https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager/security/advisories/new).
- **A translation:** in the app, choose Settings, App settings, Improve a translation. [languages.md](../docs/languages.md) says how it works.
- **A theme or a plug-in:** see [themes.md](../docs/themes.md) and [plug-ins.md](../docs/plug-ins.md).

## Changing the code

1. Install [Python](https://www.python.org/downloads/) 3.13 or newer.
2. In a copy of this project, run `python -m pip install --editable . --group dev`.
3. Open the app with `python launch.py`.
4. Read the [code guide](../docs/code-guide.md). It says where everything is.

Before you send a pull request, run:

```
ruff check .
ruff format .
python tools/check_code.py
python -m pytest
```

GitHub runs the same checks on Windows, Linux and Mac.

## Good to know

- Variables start with a short prefix that says what they hold, such as `strName` or `intPlayers`. Every file, class and function starts with a sentence that explains it.
- New features are off until somebody turns them on.
- Words on the screen are short and plain.
- Sharing a changed version? Then [your changes come back](../SHARE-BACK.md).
- What you send is used under this project's [license](../LICENSE), and may also be used in versions for businesses, see [COMMERCIAL-USE.md](../COMMERCIAL-USE.md). Only send what you wrote yourself or what its license allows.
