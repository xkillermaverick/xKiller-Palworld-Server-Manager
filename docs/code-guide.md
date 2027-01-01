# Code guide

One page for anyone who wants to change this app by hand. Two house rules, checked by `python tools/check_code.py` and by the automatic checks on GitHub:

1. Every variable starts with a short prefix that says what it holds, then a name in plain words: `strName`, `intPlayers`, `blnRunning`.
2. Every file, class and function starts with a sentence that says what it does.

## Where to find what

- `launch.py` gets the app ready and starts it. `Launcher.cmd`, `Launcher.sh` and `Launcher.command` only call it.
- The finished program is opened by `packaging/starter.c`, a small native program with the icon. Before anything runs, `packaging/checking.h` compares the app's code with the fingerprints that `tools/build_app.py` put into that program. When something was changed, `original.zip` beside it puts the files back (`packaging/putback.py`). Python and Qt are not compared, because the license of Qt lets everybody replace it. `core/ownfiles.py` does the same for a newer version the app got for itself, which needs our signature (`assets/files.sig`, `tools/signing.py`). It runs the app inside itself, on the Python beside it. `src/xkpal/start.py` decides which version of the app, which packages and which Python, and goes back when a start fails. `core/bundle.py` gets new ones and tries them out of sight first, and `core/otherpython.py` looks for a newer Python on the computer. Services and administrators always get the Python that came along.
- `src/xkpal/core/installed.py` reads what the installer was told: who accepted the agreement, and the settings a person starts with (`/AGREE`, `/DEFAULTS` in `packaging/setup.iss`).
- `src/xkpal/core` does the work and knows nothing about the window. Start with `core/engine`: one object that holds the server, the settings and every job, written in a file for each subject. The top of `core/engine/__init__.py` says what is where.
- `src/xkpal/core/settings` has every choice of the app, in one file for each subject. `store.py` reads and writes them.
- `src/xkpal/core/parts` holds the optional features, one file each. A feature that is off is never loaded.
- `src/xkpal/core/site` is the website and its control panel: who may come in, what it answers, and its protection. `server.py` takes every question and checks the right for it, `signing.py` is the way in, `uploads.py` takes files, `pages.py` gives out the page itself, `live.py` tells every open page what changed, and `core/site/answers` has the answers. `here.py` lets the browser of this computer in without a password, with a key that works once. The pages of the control panel are in `src/xkpal/assets/site/pages`.
- `src/xkpal/core/site/home.py` and `core/site/design` are the website for visitors, `assets/site/home` draws it, and `assets/site/maker` is its editor. [website.md](website.md) says how they work.
- `src/xkpal/core/linked` connects this manager to others: `line.py` keeps one connection open, `turns.py` does one job for several servers, `sharing.py` keeps their bans the same, `copying.py` copies settings, and `gateway.py` opens the site of the other one in this computer's browser. A linked manager asks the control panel of the other one, with a key instead of a password.
- `src/xkpal/core/modstore` finds mods on websites and puts them in the server: `nexus.py` and `thunder.py` each know one website, `placing.py` knows the folder for each kind of mod, `keeper.py` remembers what was put where so it can be undone. [nexus.md](nexus.md) has the rules of Nexus Mods.
- `src/xkpal/core/detective` finds out why the server closed: `gameside.py` reads what Palworld wrote, `systemside.py` what the computer wrote, `windowside.py` an error window on the screen, `setup.py` what changed since the server last ran well, and `verdict.py` decides. Every cause is one function there, asked in the order of the list at the end.
- `src/xkpal/core/watching` is what the protection watch looks at: `gates.py` who is connected to the control ports, `packets.py` floods, `programs.py` changed program files, `openings.py` settings that let strangers in. `looks.py` looks at what belongs to the server and to this app, one function for each part, and `belongings.py` remembers how it looked last time. `areas.py` is the list on the Protection page. `core/ownwork.py` notes what this app changed itself, so the watch never suspects it. It only tells. Somebody with full rights on the computer can fool it, because the notes are on the same computer.
- `src/xkpal/core/rules` has the rules for players. Each file knows one kind of rule, and `core/parts/rules.py` does what the user chose.
- `src/xkpal/core/sizing.py` recommends settings for this computer: `needs.py` is what a server with so many players needs, `disks.py` tells a fast disk from a slow one, and each piece of advice is one function.
- `src/xkpal/core/worlds` reads and changes saved worlds. `savefile.py` opens one file, `check.py` finds and repairs damage, `clean.py` finds what does not belong in a save, `sources.py` finds worlds on this computer, and `tools.py` runs the jobs: always on a copy, which is swapped in at the end.
- `src/xkpal/core/versions.py` keeps older versions of the server and changes between them. It writes down each step first, so `put_right` can end or undo a change that broke off. `versionlist.py` has the known numbers.
- `src/xkpal/core/trial` tries a new Palworld on a hidden copy of the server: `double.py` makes the copy, `flight.py` is the order of the test and finds the mod to blame, and `verdict.py` is the answer. `core/engine/trying.py` decides when a test is needed.
- `src/xkpal/core/commercial.py` says if there is a commercial license, and `productkey.py` reads the key. `usage.py` looks for signs of a business and asks the website, `reminder.py` counts the days between reminders, and `identity.py` knows which install this is. `ui/license.py` and `ui/pages/blocked.py` show it. [product-keys.md](product-keys.md) and [website-activation.md](website-activation.md) explain both.
- `src/xkpal/core/business` is for renting out servers: customers, what belongs to whom, and orders from a shop. [shop.md](shop.md) says how a shop is connected.
- `src/xkpal/core/service` looks after the server without a window. `runner.py` does the work, `turn.py` makes sure that only the window or the service does it, `deputy.py` carries what the window wants to the service, `plan.py` says what the service needs, and `onwindows.py`, `onlinux.py` and `onmac.py` put it in place.
- `src/xkpal/ui` is the window. `ui/pages` has one file for each page, `ui/widgets` the shared controls, `ui/links.py` everything that opens a web page or a folder, `ui/topbar.py` the top of the window, `ui/theme.py` the style sheet and sizes, `ui/appearance.py` the choices about the look, and `ui/flow.py` the rows that go on below when a window is narrow.
- `src/xkpal/core/colors.py` has every color and keeps words readable on them, and `core/themefile.py` reads theme files from `assets/themes` and from the user. The site gets the same colors as `/theme.css`. [themes.md](themes.md) says what goes into such a file.
- `src/xkpal/core/language.py` puts a finished sentence into the user's language, `src/xkpal/assets/languages` has the words, `ui/languages.py` changes the whole window, and `assets/site/speech.js` does the same in the browser. [languages.md](languages.md) says how it works.
- `src/xkpal/core/macpackage.py` installs a maker's own package on a Mac. ClamAV comes that way on Intel Macs, where Homebrew no longer has it ready.
- `src/xkpal/core/packages.py` asks the system's own store for a package: one line for each store, and one entry for each tool with its name there. `core/firewall.py` knows the firewalls of Windows and Linux, and `ui/wall.py` is their line in the window.
- `src/xkpal/libraries.py` lends the window a library that a Linux system lacks. Only the portable version and the AppImage bring some.
- `src/xkpal/core/catalog.py` lists every world setting with its name, limits and explanation.
- `src/xkpal/core/settingnames.py` gives each choice of the app the name it has on the screen, for the event log and the protection watch.
- `src/xkpal/ui/faces.py` draws the round badges with a player's first letters.
- `src/xkpal/services.py` has the website's addresses.
- `tools/build_app.py` builds the finished program, and `tools/pack_linux.py` packs it for each family of Linux. The table `NEEDED` there says which package brings which library. The texts of the packages are in `packaging`.
- `tests` has the tests, with a stand-in server and a stand-in website, so nothing real is needed.

## How the parts talk

The engine works in the background and publishes what happens (`Event` in `core/events.py`) and how the server is doing (`Snapshot` in `core/engine/states.py`). The window and the features listen. Slow work never runs in the window: `ui/bridge.py` carries it away and brings the answer back.

## Adding something

- A world setting: one entry in `catalog.py`. It then shows up on the page World and in the search by itself.
- A feature: one file in `core/parts`, one line in `core/features.py`, its choices in `core/settings`, and a card on the Automation page.
- A website with mods: one file in `core/modstore` with a class made from `Source` in `goods.py`, its switch in `core/settings/updates.py` and in `ui/findmods.py`, and its name in `shown.py`.
- Something the control panel can answer: a function in `core/site/answers` and one line in its `ROUTES`, with the right it needs. A page there is one file in `assets/site/pages`.
- A text: write it in English, in plain words, and show it with `shown(…)` when it is not put in one of the shared controls. `python tools/texts.py` says which languages do not have it yet.
- A language: [languages.md](languages.md) has the steps.
- A page: one file in `ui/pages` with a `create` function, and one line in `ui/pages/__init__.py`.

## Prefixes

- `str` text
- `int` whole number
- `dbl` decimal number
- `bln` yes or no
- `byt` raw bytes
- `dtm` date or time
- `lst` list
- `tup` fixed group of values
- `dic` dictionary
- `set` set without doubles
- `itr` something to loop over
- `pth` file or folder
- `fil` open file
- `fnc` function
- `typ` type
- `cor` work that has been asked for but not begun
- `obj` object of one of our own or a library's classes
- `enm` one choice out of a fixed list
- `exc` error
- `var` anything
- `log` log
- `prc` process
- `thr` thread
- `lck` lock
- `sck` network connection
- `rgx` text pattern
- `mch` result of a text pattern
- `ptr` pointer, only for talking to Windows

In the window:

- `frm` window or page
- `pnl` panel
- `lay` layout
- `wgt` any other part of a window
- `lbl` label
- `btn` button
- `txt` text box
- `cbo` drop-down list
- `chk` check box or switch
- `num` number box
- `dor` line that leads to another page
- `bar` progress bar or scroll bar
- `tbl` table or list view
- `mnu` menu
- `act` menu entry
- `tmr` timer
- `evt` event
- `sig` signal
- `pnt` painter
- `clr` color
- `fnt` font
- `pix` picture
- `img` picture in memory
- `ico` icon
- `brs` brush or pen
- `shp` shape
- `pos` position
- `rec` rectangle
- `siz` size

On the pages of the control panel, `elm` is a part of the page. The other prefixes are the same there.

A value that may also be `None` keeps the prefix of its kind. A private name has its underscore first: `_strName`.

## Fonts on the site

The site has its own small copies of the fonts, the `.woff2` files in `assets/site`, with only the letters that Latin, Greek and Cyrillic languages need. Browsers use the fonts of the device for the others. When a font is replaced, make the copy again with `pyftsubset` from the package fonttools.

## Names without a prefix

- Constants (`MAX_ANSWER`), classes, functions and properties. They are not variables.
- `self` and `cls`, as everywhere in Python.
- Names that somebody else chose: Palworld's own settings, the website's fields, and what Qt, Windows or pytest look up by name.
- The app's saved files. `intWarnMinutes` in the code is `warn_minutes` in `settings.json`, so a file from an earlier version still works. `core/files.py` translates.

## Before you share a change

```
python tools/check_code.py
ruff check .
ruff format .
python -m pytest
```
