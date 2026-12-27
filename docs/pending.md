# Still to do

## Where the work stopped

The open jobs are in [todo.md](todo.md), in working order. Versions 2.0.0, 2.1.0, 2.2.0 and 2.3.0 were published on December 27, 2026 for Windows and Linux. What comes next: the rest of linked managers and the business features (sections 5b and 5c), the crash detective and the app's own protection.

The Mac files are missing on the release pages. GitHub cancelled their builds several times because it had no free Mac computer; both kinds of Mac had built and started the app in the hours before 2.0.0 (commits `2a4474f` and `a8699dc`). When the Mac jobs of the workflow run "Build" of a tag are through, put their files on that release page, add them to `SHA256SUMS.txt`, and take the Mac paragraph out of its notes.

## Needs the real thing

- Signing in, pair codes, product keys and remote control have been tested against a stand-in website only. The real one is not online yet, and its side of remote control is not built yet.
- Waking a sleeping server when someone joins has not been tried with a real player.
- The world tools have been tried on real worlds from Steam and from servers, but a moved world has not been opened in the real game yet, and the Xbox app's folders were built by hand for the tests.
- UE4SS has not been installed on a real Windows server from this app yet. PalDefender has, on Windows and on Linux.
- Mods have been found on the real websites and put in a stand-in server. None has been loaded by a real Windows server from this app yet.
- The control site has been used by automated browsers on this network only: not by a person, not on a real phone, and not from the internet through Cloudflare or a router.
- Linked managers have only been tried between two copies of the app on one computer, not between two real ones and not over the internet.
- The Discord bot, email and phone alerts have been tested with stand-ins, not with real accounts.

## Needs a word from the owner

- Nexus Mods has to register the app before people can sign in there from inside the app. The mail is ready in [nexus.md](nexus.md). They may say no. Until then everybody downloads with the browser, which works without registration.
- Before product keys are sold, somebody who knows the law should read COMMERCIAL-USE.md. Palworld's and Steam's own agreements do not allow commercial use without asking them.

## Ideas that are not built

- An own editor for players and Pals. PalworldSaveTools does this today.
- Passing chat between the game and Discord.
- Other languages.
- A check from outside that the game port is open.

## For the website

The website's own two files are the agreement: `SIGNIN_PAIRCODES_KEYS.md` for signing in, pair codes, product keys and offline days, and `PALWORLD_TOOL.md` for remote control, updates, the logo and the switches. The app follows both, with these notes:

- A license for good is asked about only together with a check for updates. An account that is not activated yet, and a license with a limit, are asked about once a day.
- Offline mode closes the website for every part of the app. Updates then come from GitHub.
- The switches for apps that are not activated cover every optional part, not only Discord: `discord.status`, `discord.commands`, `discord.alerts` and `part.` with the name of each feature, such as `part.backups`. The full list is in `palworld-manager.json`. All of them start as on, so today nothing is limited. The names never change. Starting, stopping, world settings, backups by hand and app updates have no switch.
- The app ignores `sign` for now and checks `sha256` instead.
- The website has to offer version 2.0.0 or later, or the app sees nothing new.
- Each extra server runs as its own window and signs in by itself.
- Drop orders that are more than a few minutes old, so a computer that was off does not carry them out later.

### More than one person for each server

Wanted by xKillerMaverick, not built yet on either side. Nothing here breaks the current agreement, because the app ignores fields it does not know.

- The owner of the account that is signed in invites other accounts to a server and gives each one its own permissions: see the server, and one tick for each of the seven orders (start, stop, restart, save, backup, update, announce). Only the owner can invite, change permissions or sign the computer out.
- Useful extras: ready-made roles (Watcher, Helper, Admin), access that ends on a date, a limit on how often someone may restart, and a page that lists who did what.
- The website checks the permission on its own server for every order. Hiding a button is not enough.
- An order may carry an extra field `by` with the name of the person who asked, at most 60 characters, as plain text. The app writes it in its event log and shows it as text only.
- The app may carry an extra field `allowed` in its report: the list of orders the owner allows on that computer. The website should hide the others. The app refuses them anyway, with `ok: false`.
- Taking someone's access away must also drop the orders of that person which have not been sent yet.
