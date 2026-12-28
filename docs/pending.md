# Still to do

## Where the work stopped

December 28, 2026. The open jobs are in [todo.md](todo.md); this is the order for the next days.

**3.1.0 is released.** Made from commit `300012c`. All checks and the build passed (runs 52249158236 and 52249159052), and the files on the page are the ones of that build.

**3.2.0, the new look, is half built and is on `main`.** It opens and works, but it is not ready to be released: until it is, commits here carry `[skip ci]`.

Done: the engine for looks (`core/skin.py`, `core/colors.py`, `core/arrangement.py`, `core/themefile.py`), one file for the whole look (`core/lookfile.py`) and the check for files from outside (`core/airlock/`); in the window the new sidebar, the bar at the top, the layered landscapes (`ui/scenery/`), the dashboard with cards that can be moved, hidden and added, and the counting of busy hours (`core/busyhours.py`).

Done as well, with tests: the commercial license (`core/commercial.py`, `core/productkey.py`, `ui/license.py`), the reminders (`core/reminder.py`), false alarms and blocking (`core/usage.py`, `ui/pages/blocked.py`). [product-keys.md](product-keys.md) says how keys are made. The website's side is described below.

Next, in this order:

0. Settings from an old file and the link with AMP (section 2 of the list). AMP writes `PalWorldSettings.ini` again at every start, so changes have to go to AMP as well.
1. Appearance page (`ui/look/form.py`, `ui/pages/appearance.py`). It has the old choices only. Missing: tabs for colors, shapes, background and pages; own pictures and videos through `lookfile.take_background`; the sliders that fill `dicLook`; Save look, Open look, Undo and Reset; the window that shows what is in a file before it is used.
2. Players page: busy hours by weekday and hour with a quiet hour for restarts, from `objHours` of the player history; details of the chosen player; less empty room.
3. The frame around "Dashboard" at the start should only show for people who use the keyboard. A switch "Redraw added pictures" on the Protection page.
4. The control panel and the website: the same looks, order and backgrounds, and a layout of its own for phones, tablets and wide screens.
5. Videos: keep QtMultimedia in the finished app (`tools/build_app.py`, `tools/pack_linux.py`) and name FFmpeg in the list of licenses.
6. Every page in light and dark, small windows, fingers, German, Japanese and Russian. Then the translations (57 texts are missing), new pictures for the README, the changelog, the whole test suite, Check and Build, and version 3.2.0.

**3.3.0 comes right after it:** accounts on a real database, ranks and better names for the roles (section 8), the website as a PHP package for rented web space (section 8), and the app on rented servers, in containers and in the panels of hosting companies (section 10).

**GitHub.** Every finding of the code scan is fixed or closed with a reason, and no warning is open. Still to do: more pages for the wiki, a public board with the plans, a page of its own through GitHub Pages, and the picture for shared links, which only the owner can upload (Settings, General, Social preview).

## Needs the real thing

- Signing in, pair codes, product keys and remote control have been tested against a stand-in website only. The real one is not online yet, and its side of remote control is not built yet.
- Waking a sleeping server when someone joins has not been tried with a real player.
- The world tools have been tried on real worlds from Steam and from servers, but a moved world has not been opened in the real game yet, and the Xbox app's folders were built by hand for the tests.
- The service has been set up, handed over and removed with the real server on Windows Server and Ubuntu at GitHub, but not on somebody's own Windows 10 or 11, and never on a Mac. Shutting down a real computer with it has not been tried.
- The packages for Linux have been installed, opened and removed in containers of each system, without a screen. Nobody has used them on a real desktop yet. Opening a port has been tried with the real firewalld and ufw, but the button only without the password window of a desktop.
- Always open as administrator has only been tried by automatic tests.
- The control panel, the website and the page maker have been used by automated browsers on this network only: not by a person, not on a real phone, and not from the internet through Cloudflare or a router.
- Linked managers have only been tried between two copies of the app on one computer, not between two real ones and not over the internet.
- The crash detective has read real crashes from the real Windows event log and names a real mod that stops a real server, but it has not seen a real server crash in the middle of a game.
- The protection watch and the player rules have been tested with stand-ins for attackers and players. On Windows the server does not write down wrong passwords, so there they are only noticed by the number of connections. Connections into a container cannot be seen, and a Mac does not list connections without administrator rights.
- Older servers from Steam have been fetched from a stand-in only, because it takes an account that owns Palworld. Keeping a version and going back to it has been done with the real server.
- The settings recommended for this computer are rules of thumb until people have played for ten minutes. They have not been compared with a full server.
- The translations were made by a machine, and no native speaker has read them yet. [languages.md](languages.md) says how to put a word right.
- The Discord bot, email and phone alerts have been tested with stand-ins, not with real accounts.

## Needs a word from the owner

- Nexus Mods has to register the app before people can sign in there from inside the app. The mail is ready in [nexus.md](nexus.md). They may say no. Until then everybody downloads with the browser, which works without registration.
- Before a business gets a license, somebody who knows the law should read COMMERCIAL-USE.md. Palworld's and Steam's own agreements do not allow commercial use without asking them.

## Ideas that are not built

- An own editor for players and Pals. PalworldSaveTools does this today.
- Passing chat between the game and Discord.
- A language of its own for the messages that go to Discord, Telegram, phones and into the game.
- Languages that Palworld itself does not have.
- A check from outside that the game port is open.

## Wishes of December 28, 2026

- [x] Dynamic DNS for the server, with 22 services and every other one that knows dyndns2, or the service's own program (`core/hosting/namehosts.py`, `core/parts/homename.py`).
- [x] Where to get a free or paid name (`ui/names.py`).
- [x] Web servers are installed only when somebody turns the address on, and after a question. The version can be chosen (`ui/programs.py`).
- [ ] An own save editor: players, Pals, guilds, bases. Ideas from PalStudio, PalworldSaveTools, Pal Editor and Save Studio.
- [ ] Websites of the user: folder, PHP with a choice of versions, database, address.
- [ ] File permissions for websites, checked and repaired, on Linux and Windows.
- [ ] Protection of a website's files, and robots.txt, llms.txt, security.txt and the other standard files from simple choices.
- [ ] Go through the bots, server managers and tools for Palworld that nobody looks after any more, and take over every idea that is missing here.
- [ ] Activation when xkillerclan.com does not answer. The site is down, there is no internet, or offline mode is on: everything stays on except the commercial parts, however long it takes. The site works for others but this computer blocks it: warnings, and after 30 days it locks. A running server is never stopped.
- [ ] The installer offers offline mode and takes a product key. It leaves out the engine code of the commercial parts. Their pages show, and the code is fetched after the key is accepted.
- [ ] Parts nobody uses need not be installed. They are fetched from GitHub when somebody turns them on.
- [ ] The commercial code in a private repository. While it is in the public one, everybody can get it there. xKillerMaverick decides.
- [x] Backups work together with the ones Palworld makes itself (`core/gamecopies.py`). The Backups page shows both, says who makes them, and offers another disk when everything is on one.
- [x] Affiliate links. Namecheap does not allow them in an app, so they belong on a page of the website, and the app points to it with the words "Paid links" (`ui/names.py`). A switch hides that, and the agreement, the privacy page and [website-activation.md](website-activation.md#paid-links) cover it.
- [ ] The page with the paid links on xkillerclan.com. xKillerMaverick has to join the partner programs himself.
- [x] A timetable: update, restart, start, stop, save, back up, check the files, send a message, use a preset, or run a command. At set times on chosen days, every few minutes or hours, or once on a date.
- [x] A check for updates each time the server starts.
- [x] Events: a preset from one date to another, such as double XP on a weekend, and back again by itself.
- [x] Older versions of the server (`core/versions.py`, `ui/olderversions.py`). Steam needs an account that owns the game for them.
- [ ] That list of versions grows by itself.
- [x] Saves of 1.1.1 are read. The real server made them: its own world, and older worlds that it had opened and saved again.
- [ ] A world changed by the own editor is opened and saved by the real server, and the changes are still there.
- [x] A feature is "disabled", not paused. Its place in the app and in the control panel says so, and why. One that moves to the commercial license says that once, and then "Commercial license required." (`ui/closed.py`).
- [x] A disabled feature can protect worlds: for some versions of Palworld or of the app only, and the app looks once more before it changes a world.
- [ ] Tell xKillerMaverick when both projects are done: this one complete and then its bugs fixed, Windows Manager repaired so that everything works, with its legal texts.
- [x] The switches for free parts stay. They cost a computer one small file and a look-up, and nothing is installed or removed by them.

### Ideas from other tools

Read on December 28, 2026: more than 40 managers, bots and panels out of 307 projects found on GitHub, and xKillerMaverick's own older ones. Only what is missing here is listed. Where a license does not allow taking code, only the idea counts.

**Server**

- [x] Skip the backup when nobody played since the last one ([palserver-gui](https://github.com/palserver-gui/palserver-gui)).
- [x] Backups made by hand never age out ([PalworldServerLauncher](https://github.com/SSyl/PalworldServerLauncher)).
- [ ] After a crash: exit code, time online and Palworld's own reason in one line ([PalworldServerLauncher](https://github.com/SSyl/PalworldServerLauncher), [Palisade](https://github.com/Shakes63/palisade)).
- [ ] Look from outside if players can reach the port, and warn when RCON or the REST API can be reached too ([PalworldServerLauncher](https://github.com/SSyl/PalworldServerLauncher)).
- [ ] Say when the internet provider shares one address between customers, and offer Tailscale or playit.gg ([palserver-gui](https://github.com/palserver-gui/palserver-gui)).
- [ ] Freeze the program while nobody plays instead of closing it, and wake it at the first knock ([palworld-server-docker](https://github.com/thijsvanloef/palworld-server-docker), [PalWorldServerProxy](https://github.com/krova/PalWorldServerProxy)).
- [ ] Open ports on pfSense, UniFi and MikroTik routers with one click ([Palisade](https://github.com/Shakes63/palisade)).
- [ ] Backups to WebDAV, SFTP or a Discord channel ([palworld-panel](https://github.com/uitok/palworld-panel), [palbot](https://github.com/dkoz/palworld-palbot)).
- [ ] A proxy for downloads, for countries where Steam or GitHub is slow ([palworld-panel](https://github.com/uitok/palworld-panel)).
- [x] A support file with versions, settings and logs, without passwords, is under Settings, App, Save report ([AutoPalExpress](https://github.com/Kvitekvist/AutoPalExpress)).
- [ ] Gaps in the graphs stay gaps, and one more graph for seven days ([MystTiq](https://github.com/Wad3M/MystTiq-Palworld-Server-Manager)).

- [ ] Run a program at a set time, for people who have their own scripts.
- [ ] The timetable in the control panel, not only in the app.

**Players and map**

- [ ] Points for time online, a shop, kits, and a Pal catching game ([palbot](https://github.com/dkoz/palworld-palbot), [Sphere](https://github.com/projectsphere/sphere)).
- [ ] The game's chat in Discord and back, and between servers ([Sphere](https://github.com/projectsphere/sphere)).
- [ ] Link a Discord account with a player, and a role for whoever is linked or invited ([Ahhh-Bot](https://github.com/zensi-dev/Ahhh-Bot)).
- [ ] The player list as a file for a spreadsheet, and ban somebody who is not online ([PalworldServerTools](https://github.com/shupershuff/PalworldServerTools)).
- [ ] Milestones and achievements of players, told in Discord and in the game (xKiller Clan Server Tool).
- [ ] Trails, own pins, bosses and landmarks on the map, last place of players who left, and a click that fills in coordinates ([palworld-admin-panel](https://github.com/TheWISPRer/palworld-admin-panel), [palserver-gui](https://github.com/palserver-gui/palserver-gui)).
- [ ] Teleport points and player to player, through PalDefender ([MystTiq](https://github.com/Wad3M/MystTiq-Palworld-Server-Manager)).
- [ ] Players of each day, and how much is said in the chat ([palworld-admin-panel](https://github.com/TheWISPRer/palworld-admin-panel)).
- [ ] Sign in with Steam on the website before joining ([palworld-admin](https://github.com/Lukium/palworld-admin)).

**Discord and alerts**

- [ ] A question before stop and restart in Discord ([PalworldServerLauncher](https://github.com/SSyl/PalworldServerLauncher)).
- [ ] The number of players as the name of a voice channel ([palworld-server-manager](https://github.com/TRRabbit/palworld-server-manager)).
- [ ] The last lines of the log in Discord (xKiller Clan Server Tool).
- [ ] Alerts to WeCom, DingTalk, Bark, Gotify and Home Assistant ([PalworldServerTools](https://github.com/shupershuff/PalworldServerTools)).
- [ ] Own words for each message, without a sound when wanted ([palworld-server-docker](https://github.com/thijsvanloef/palworld-server-docker)).

**Mods**

- [ ] Sets of mods to switch between, and the order in which they load ([MystTiq](https://github.com/Wad3M/MystTiq-Palworld-Server-Manager)).
- [ ] The mods a player needs, as one download with a short guide ([palworld-dashboard](https://github.com/Dhampyru/palworld-dashboard)).
- [ ] Players wish for mods, and the owner agrees or not ([AutoPalExpress](https://github.com/Kvitekvist/AutoPalExpress)).
- [ ] Change the numbers of each kind of Pal through PalSchema ([palserver-gui](https://github.com/palserver-gui/palserver-gui)).

**World tools**

- [ ] The active world is chosen from a list, one player's save is deleted, and a co-op host character is noticed and offered the repair ([palserver-gui](https://github.com/palserver-gui/palserver-gui)).
- [ ] Breeding: every pair for a Pal, and the shortest way there ([Palworld Panel](https://github.com/uitok/palworld-panel), [PalCalc](https://github.com/tylercamp/palcalc)).
- [ ] How far the levels of the players are apart ([MystTiq](https://github.com/Wad3M/MystTiq-Palworld-Server-Manager)).

## For the website

The website's own two files are the agreement: `SIGNIN_PAIRCODES_KEYS.md` for signing in, pair codes, product keys and offline days, and `PALWORLD_TOOL.md` for remote control, updates, the logo and the switches. The app follows both, with these notes:

- A license for good is asked about only together with a check for updates. An account that is not activated yet, and a license with a limit, are asked about once a day.
- Offline mode closes the website for every part of the app. Updates then come from GitHub.
- **The switches on xkillerclan.com decide what is free, for everybody at once.** Off means that part needs a license or an activated account. They cover the optional parts, most pages, and Customers. The table is in [website-activation.md](website-activation.md#what-is-free), and `src/xkpal/assets/free.json` holds what counts until the website answers. The same settings file can pause a part, say why, and carry messages and greetings with a picture. Starting and stopping the server, its settings file, updates of the app and getting your own files back can never be switched off.
- **New and needed for 3.2.0: every answer is signed.** The app ignores an answer without a valid signature, so nobody can put a false website in between. [How the website signs](website-activation.md#every-answer-is-signed).
- An update from the website needs `sign` as well as `sha256`. The build makes it. Without it the app takes the update from GitHub.
- **New and needed for 3.2.0: activation**, at `api/apps/palworld-manager/use`. It is off until the website says `"activation": true` in the settings answer. While it is off, the app sends no ID, nobody is reported or blocked, and every "Not a business" counts. [How it works](website-activation.md).
- Keys that begin with `XKPAL-` never reach the website. How it can make them, and the new fields `commercial` and `until`, are in [product-keys.md](product-keys.md).
- The website has to offer version 2.0.0 or later, or the app sees nothing new.
- Each extra server runs as its own window and signs in by itself.
- Drop orders that are more than a few minutes old, so a computer that was off does not carry them out later.

- **New and needed for 3.2.0: two promises of the privacy page.** Installs that were silent for 12 months are deleted, and IP addresses after 30 days. [What to do](website-activation.md#privacy).

### Activation, false alarms and blocking

Only needed once activation is to be turned on, and only on the website. What the app sends, what the website answers, the tables, the administrator's page and a list to try it with are in [website-activation.md](website-activation.md).

### More than one person for each server

Wanted by xKillerMaverick, not built yet on either side. Nothing here breaks the current agreement, because the app ignores fields it does not know.

- The owner of the account that is signed in invites other accounts to a server and gives each one its own permissions: see the server, and one tick for each of the seven orders (start, stop, restart, save, backup, update, announce). Only the owner can invite, change permissions or sign the computer out.
- Useful extras: ready-made roles (Watcher, Helper, Admin), access that ends on a date, a limit on how often someone may restart, and a page that lists who did what.
- The website checks the permission on its own server for every order. Hiding a button is not enough.
- An order may carry an extra field `by` with the name of the person who asked, at most 60 characters, as plain text. The app writes it in its event log and shows it as text only.
- The app may carry an extra field `allowed` in its report: the list of orders the owner allows on that computer. The website should hide the others. The app refuses them anyway, with `ok: false`.
- Taking someone's access away must also drop the orders of that person which have not been sent yet.
