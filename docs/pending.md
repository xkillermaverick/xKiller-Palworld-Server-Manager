# Still to do

## The name

Since January 1, 2027 the app is **xKiller Outpost**. What people see has the new name. What only programs see keeps the old one, because a change would lose something: the folder with the settings of everybody who had the app before (`paths.BEFORE`), the password store (`vault.SERVICE`), the key of the hidden passwords (`secrets._ENTROPY`), the mark of the computer (`identity._APP`), the identity for Windows and its installer, the package names of Linux, the names of services, and `xKiller-Palworld-Manager-<version>.zip`, which every older version looks for when it updates itself. `.github/workflows/build.yml` installs 3.6.0 and renews it, with its service.

The repository is called **xKillerOutpost** since January 1, 2027 (the owner renames it himself on GitHub). GitHub leads from the old address to the new one, as long as nobody makes a repository with the old name again. Files of both names count as ours (`NAMES`). Version 3.6.0 and older only take an update from GitHub whose address has the old name: they still say that a new version is there, and lead to the download page, so their users load 3.7.0 by hand once. An update from the website they install by themselves as before.

## Where the work stopped

January 1, 2027, afternoon. Everything is on `main` as 3.7.0 and **nothing of it is released**: that needs the owner's word, a tag and a second look at the notes.

Added last, after that morning's build:

- **Give** items, Pals, experience and technology points, and send one player to another (`core/giving.py`), both through PalDefender.
- **Points and shop**: players collect points for their time and get things for them.
- **The map** shows ways, last places and your own pins. A mod has a full page and installs by itself.
- **The account card** shows rank, picture and badges of whoever is signed in with an xKiller account.
- **The installer asks** when a newer version is out (`packaging/newest.iss`).
- **Caddy** starts without HTTP/3 when another program holds its port for UDP (`front._udp_taken`).
- **The name of the repository** is xKillerOutpost everywhere.

Before the release, `KEY_MAKERS` and `WEBSITE_KEYS` in `src/xkpal/services.py` get new public halves, and `UPDATE_KEYS` a second one beside the first. The owner makes the keys on his own computer, as [product-keys.md](product-keys.md) says.

Giving, sending and the shop were only tried with a stand-in of PalDefender. A real server with PalDefender has to come next, before the release.

January 1, 2027: servers of other games are in (section 5d of [todo.md](todo.md) says what is left). He wants one tool for every server, so 5d goes before the list below, and Command keeps what belongs to a PC.

December 30, 2026. The open jobs are in [todo.md](todo.md); this is the order for the next days.

Everything of 3.7.0 was built and opened on real computers at GitHub on January 1 (run 53093960330): Windows on Intel and ARM, both Macs, 18 kinds of Linux. Nothing was published.

On `main` as 3.7.0, not released yet (the whole list is at the top of `assets/changelog.txt`): the launcher of Windows shows a native preloader (`packaging/preloader.h`), the choice of a Python (`core/otherpython.py`), new installations go into `Program Files\xKiller Clan`; any antivirus of the computer can scan (`core/scanners/other.py`: ESET, Kaspersky, Avast, AVG, Bitdefender for businesses and Emsisoft by their own program, all others through AMSI; never tried with a real one); guilds, chests of a base, Pals as a file and breeding in the save editor; the app says when nobody can reach the internet address; alerts to Gotify, Bark, WeCom, DingTalk and Home Assistant; icon, manifest, humans.txt and ads.txt for the user's websites; the app without a screen and in a container; the event log as files, with designs that the website can renew (`core/eventfile.py`, `core/eventlook.py`, `assets/log.json`); the themes of the website's gallery under Appearance (DLC). The antivirus door of Windows (AMSI) was tried on a real Windows at GitHub (run 52928393134). The checks passed on Windows and Linux (run 52793090854). The Intel Mac at GitHub sometimes has no internet, then the tests with real programs fail there.

Added in the evening of December 31: seasons (`core/seasons.py`), the report of a month with a promised time online (`core/online.py`), another server like this one and the room that is left (`core/another.py`, `sizing.room_left`), signed messages to other systems, "View as" for customers, a world that can be taken along after the end, and the download of a test that is used for the update. Seasons ran on a real Palworld server at GitHub (run 53061885921). The rest was only tried with the stand-in server.

`test_wordpress` failed now and then on Windows: the database had only just started and turned the first page away. Since December 31 a website with a database is asked again before it is called broken (`House._ask`).

Releases so far: 3.2.0 (agreement, product keys, timetable, dynamic DNS), 3.3.0 (the new look), 3.4.0 (save editor), 3.5.0 (save editor and timetable in the control panel, seven-day graphs, what happens when the website is away) and **3.6.0** (websites of the user), published with every file, both Macs too. 3.3.0 and 3.5.0 have no file for Macs with an M chip, because GitHub had none of those computers free. Everybody should use 3.6.0.

**3.6.0 is the websites of the user**: PHP, MariaDB, standard files, the security check and the repair of permissions (`core/websites`, `core/hosting`, `ui/websites.py`). Each one has backups with its database, and an empty folder can get a new WordPress. They are in the control panel too since the versions after 3.6.0. Since January 1 the app keeps every WordPress up to date (`core/websites/care.py`, and `assets/wordpress-care.php`, which runs inside of it over `fastcgi.py`) and sets a new one up with its owner. The app also gives the settings for a web server of the user (nginx, Apache, Caddy, IIS), for the control panel and for the other websites (`core/hosting/ownserver.py`).

3.5.0 has a broken save editor in the window: Pals and items are not drawn. The one in the control panel works. 3.6.0 repairs it.

At the end the whole suite passed on Windows, Linux and Mac (run 52374520491). The build of 3.6.0 needed a second try for two jobs (run 52374141293): a slow Windows computer, repaired on main, and the Intel Mac that stopped answering, see below.

Another bot goes on from here. [AGENTS.md](../AGENTS.md) says how to work on this.

Next, in this order:

1. **Parts on demand.** The installer leaves out what nobody uses and fetches it later from GitHub, has an offline mode, and takes a product key. A signed list of the parts (`core/packs.py`, not there yet). The commercial code comes only after a valid key. The window always shows everything.
2. **Save editor:** missions, and the raw data for people who know what they do. Guilds, chests of a base, Pals as a file and breeding are done and part of the next release.
3. **Websites:** done. A MySQL or MariaDB that was on the computer before can be used too (`core/websites/theirs.py`); what is in one database does not move to the other by itself.
4. **The look:** more landscapes and a storm, and the control panel, the website and the page maker with the same care as the window: a grid of 4 pixels, equal rows, one accent, one bright thing on each screen, contrast of at least 4.5 to 1. The timetable and the save editor in German and Japanese.
5. The small ideas under "Ideas from other tools" that need no account and no other program.
6. Accounts on SQLite (section 8 of the list), settings in from old INI files and out to AMP (section 2), and the app on rented servers and in containers (section 10).
7. A last pass for bugs, speed and security, new pictures for the README, and then a report to xKillerMaverick.

Small things left over:

- [x] A test that remote control is refused while the website is dark after a hack.
- [x] The line about the agreement in `COMMERCIAL-USE.md`.
- [x] A hint for Xbox and PlayStation under "How players join".
- [x] At some widths of the window the last Pals or items of a box were out of sight, because Qt put one tile less in a line than there was room for. Repaired after 3.6.0 in `ui/worldedit/tiles.py`, part of the next release.
- [x] The self-test of a finished build does not say that the version runs well, so a slow computer could take a new version for a broken one. Repaired after 3.6.0 in `core/bundle.py`, part of the next release.
- [x] An Intel Mac stopped answering in the self-test of 3.5.0, 3.6.0 and 3.7.0, always in the very first start after the build, and always on macOS 26 (every second try at GitHub asks macOS 15, so the second try passed). Found on January 1 with `sample` (job 164439447541): when its first window comes to the front, Qt compares the icon of the app with the usual one, and the icon service of macOS never answers (`QCocoaIntegration::focusWindowChanged`, `ISConcreteIcon generateImageWithDescriptor`). A second start does not help (run 53111306894), so it would have hit people too. Since then the app tells Qt not to ask (`leave_icon_alone` in `ui/app.py`).

**GitHub.** Every finding of the code scan is fixed or closed with a reason, and no warning is open. Still to do: a public board with the plans, a page of its own through GitHub Pages, and the picture for shared links, which only the owner can upload (Settings, General, Social preview).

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

- Languages that Palworld itself does not have.
- A check from outside that the game port is open.

## Wishes of December 28, 2026

- [x] Dynamic DNS for the server, with 22 services and every other one that knows dyndns2, or the service's own program (`core/hosting/namehosts.py`, `core/parts/homename.py`).
- [x] Where to get a free or paid name (`ui/names.py`).
- [x] Web servers are installed only when somebody turns the address on, and after a question. The version can be chosen (`ui/programs.py`).
- [x] An own save editor for players, Pals and items. Ideas from PalStudio, PalworldSaveTools, Pal Editor and Save Studio.
- [x] The save editor on the control panel, also on a phone.
- [x] The save editor for guilds (name, leader, base level), the chests of a base and the one the guild shares (`core/worlds/guilds.py`, `chests.py`), and Pals as a file (`palfile.py`). In the window and on the control panel. Tried on worlds with one player and one base; a guild with several members only by moving its parts by hand.
- [x] Websites of the user: folder, PHP with a choice of versions, database, address.
- [x] Websites of the user in the control panel (`core/site/answers/websites.py`): state, on and off, backups and the way back, the security check, PHP's errors, and the settings that are safe from afar. Folder, port, address, database and what PHP may do stay in the window: whoever broke in there could open any folder. It has a right of its own, which customers never get.
- [x] File permissions for websites, checked and repaired, on Linux and Windows.
- [x] Protection of a website's files, and robots.txt, llms.txt, security.txt and the other standard files from simple choices.
- [ ] Take over every idea that is missing here from the bots, managers and tools nobody looks after any more. They are read; what is open stands below.
- [x] Activation when xkillerclan.com does not answer (`core/outside.py`). The site is down, there is no internet, or offline mode is on: everything stays on except the commercial parts, however long it takes. The site works for others but this computer blocks it: warnings, and after 30 days it locks. A running server is never stopped.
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
- [x] A world changed by the own editor is opened and saved by the real server, and the changes are still there.
- [x] A feature is "disabled", not paused. Its place in the app and in the control panel says so, and why. One that moves to the commercial license says that once, and then "Commercial license required." (`ui/closed.py`).
- [x] A disabled feature can protect worlds: for some versions of Palworld or of the app only, and the app looks once more before it changes a world.
- [ ] Tell xKillerMaverick when both projects are done: this one complete and then its bugs fixed, Windows Manager repaired so that everything works, with its legal texts.
- [x] The switches for free parts stay. They cost a computer one small file and a look-up, and nothing is installed or removed by them.

### Ideas from other tools

Read on December 28, 2026: more than 40 managers, bots and panels out of 307 projects found on GitHub, and xKillerMaverick's own older ones. Only what is missing here is listed. Where a license does not allow taking code, only the idea counts.

**Server**

- [x] Skip the backup when nobody played since the last one ([palserver-gui](https://github.com/palserver-gui/palserver-gui)).
- [x] Backups made by hand never age out ([PalworldServerLauncher](https://github.com/SSyl/PalworldServerLauncher)).
- [x] After a crash: exit code, time online and Palworld's own reason in one line ([PalworldServerLauncher](https://github.com/SSyl/PalworldServerLauncher), [Palisade](https://github.com/Shakes63/palisade)).
- [ ] Look from outside if players can reach the port, and warn when RCON or the REST API can be reached too ([PalworldServerLauncher](https://github.com/SSyl/PalworldServerLauncher)).
- [x] Say when the internet provider shares one address between customers, or a second router is in front, and offer playit.gg (`core/routers.py`). Only routers with UPnP tell their address. Tried with a played router ([palserver-gui](https://github.com/palserver-gui/palserver-gui)).
- [ ] Freeze the program while nobody plays instead of closing it, and wake it at the first knock ([palworld-server-docker](https://github.com/thijsvanloef/palworld-server-docker), [PalWorldServerProxy](https://github.com/krova/PalWorldServerProxy)).
- [ ] Open ports on pfSense, UniFi and MikroTik routers with one click ([Palisade](https://github.com/Shakes63/palisade)).
- [x] Backups to WebDAV and S3 (`core/away.py`): after each backup, thinned there too, and brought back on a new computer. Tried against a small server of our own, and the signature against Amazon's published example. SFTP needs another library and is left out ([palworld-panel](https://github.com/uitok/palworld-panel), [palbot](https://github.com/dkoz/palworld-palbot)).
- [x] A proxy for downloads, for countries where Steam or GitHub is slow (`download.use_proxy`). SteamCMD gets it too, but nobody has seen yet if it listens ([palworld-panel](https://github.com/uitok/palworld-panel)).
- [x] A support file with versions, settings and logs, without passwords, is under Settings, App, Save report ([AutoPalExpress](https://github.com/Kvitekvist/AutoPalExpress)).
- [x] Gaps in the graphs stay gaps, and one more graph for seven days ([MystTiq](https://github.com/Wad3M/MystTiq-Palworld-Server-Manager)).

- [x] Run a program at a set time, for people who have their own scripts. It is a kind of entry in the timetable and is chosen in the window only: from the control panel a stolen password could otherwise run anything.
- [x] The timetable in the control panel, not only in the app.

**Players and map**

- [x] Points for time online, a shop and kits: Players, Points and shop (`core/parts/rewards.py`), also on the control panel. Players type `!points`, `!shop` and `!buy`. A Pal catching game is not built: that belongs to the Discord bot of the website ([palbot](https://github.com/dkoz/palworld-palbot), [Sphere](https://github.com/projectsphere/sphere)).
- [x] The game's chat in Discord and back: Bots, Discord, Channel for the game's chat. The way back needs Discord's Message Content Intent. Tried with stand-ins only. Between servers is not built ([Sphere](https://github.com/projectsphere/sphere)).
- [ ] Link a Discord account with a player, and a role for whoever is linked or invited ([Ahhh-Bot](https://github.com/zensi-dev/Ahhh-Bot)).
- [x] The player list as a file for a spreadsheet, and ban somebody who is not online ([PalworldServerTools](https://github.com/shupershuff/PalworldServerTools)).
- [x] Milestones of players, told in Discord and in the game: every tenth level, and 10 to 5,000 hours on this server (xKiller Clan Server Tool). Achievements of their own are not built.
- [x] Trails, own pins and the last place of players who left on the map, while its page is open. Bosses and landmarks are left out: their places are only in databases without a license ([palworld-admin-panel](https://github.com/TheWISPRer/palworld-admin-panel), [palserver-gui](https://github.com/palserver-gui/palserver-gui)).
- [x] Player to player, through PalDefender: Teleport on the Players page, and `teleport` for the bots. Points are left out, because PalDefender only knows the way to another player. Written after its documentation and tried with a stand-in only ([MystTiq](https://github.com/Wad3M/MystTiq-Palworld-Server-Manager)).
- [x] Players of each day, and how much is said in the chat: the last thirty days on the Players page, History (`BusyHours.dicDays`). No names are kept in it ([palworld-admin-panel](https://github.com/TheWISPRer/palworld-admin-panel)).
- [ ] Sign in with Steam on the website before joining ([palworld-admin](https://github.com/Lukium/palworld-admin)).

**Discord and alerts**

- [x] A question before stop and restart in Discord ([PalworldServerLauncher](https://github.com/SSyl/PalworldServerLauncher)).
- [x] The number of players as the name of a voice channel ([palworld-server-manager](https://github.com/TRRabbit/palworld-server-manager)).
- [x] The last lines of the log in Discord (xKiller Clan Server Tool).
- [x] Alerts to WeCom, DingTalk, Bark, Gotify and Home Assistant: paste the address under Other service, the app recognizes it. Not tried with real accounts ([PalworldServerTools](https://github.com/shupershuff/PalworldServerTools)).
- [x] Own words for each message, without a sound when wanted: Alerts, Message ([palworld-server-docker](https://github.com/thijsvanloef/palworld-server-docker)).

**Mods**

- [x] Sets of mods to switch between (Mods, Sets of mods). The order in which they load is still open: UE4SS and Pak files each have a rule of their own. The idea is from ([MystTiq](https://github.com/Wad3M/MystTiq-Palworld-Server-Manager)).
- [x] The mods a player needs: the element Mods on the website names each one that is on, with its version and the page to get it. Not as one download, because the files belong to their authors ([palworld-dashboard](https://github.com/Dhampyru/palworld-dashboard)).
- [ ] Players wish for mods, and the owner agrees or not ([AutoPalExpress](https://github.com/Kvitekvist/AutoPalExpress)).
- [ ] Change the numbers of each kind of Pal through PalSchema ([palserver-gui](https://github.com/palserver-gui/palserver-gui)).

**World tools**

- [ ] The active world is chosen from a list, one player's save is deleted, and a co-op host character is noticed and offered the repair ([palserver-gui](https://github.com/palserver-gui/palserver-gui)).
- [x] Breeding: every pair for a Pal, and the shortest way there, under World tools in the window and beside the save editor on the control panel (`core/worlds/breeding.py`) ([Palworld Panel](https://github.com/uitok/palworld-panel), [PalCalc](https://github.com/tylercamp/palcalc)).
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
