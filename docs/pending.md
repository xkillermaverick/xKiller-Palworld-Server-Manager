# Still to do

## Where the work stopped

The open jobs are in [todo.md](todo.md), in working order. Version 2.0.0 is on `main` but has not been published as a GitHub release.

## Needs the real thing

- Remote control has been tested against a stand-in website only. The real one is not online yet.
- Waking a sleeping server when someone joins has not been tried with a real player.
- UE4SS has not been installed on a real Windows server from this app yet. PalDefender has, on Windows and on Linux.
- The Discord bot, email and phone alerts have been tested with stand-ins, not with real accounts.

## Ideas that are not built

- An EXE for Windows. An unsigned one can still show a SmartScreen warning.
- An own editor for players and Pals. PalworldSaveTools does this today.
- Passing chat between the game and Discord.
- Other languages.
- A check from outside that the game port is open.
- Browsing Nexus Mods from the app.

## For the website

- The app ignores `sign` for now and checks `sha256` instead.
- The website has to offer version 2.0.0 or later, or the app sees nothing new.
- The Windows package needs the EXE build. Until then the app points to the download page.
- Each extra server runs as its own window and needs its own product key or pair code.
- Drop orders that are more than a few minutes old, so a computer that was off does not carry them out later.

### More than one person for each server

Wanted by xKillerMaverick, not built yet on either side. Nothing here breaks the current agreement, because the app ignores fields it does not know.

- The owner of the product key or pair code invites other accounts to a server and gives each one its own permissions: see the server, and one tick for each of the seven orders (start, stop, restart, save, backup, update, announce). Only the owner can invite, change permissions or remove the key.
- Useful extras: ready-made roles (Watcher, Helper, Admin), access that ends on a date, a limit on how often someone may restart, and a page that lists who did what.
- The website checks the permission on its own server for every order. Hiding a button is not enough.
- An order may carry an extra field `by` with the name of the person who asked, at most 60 characters, as plain text. The app writes it in its event log and shows it as text only.
- The app may carry an extra field `allowed` in its report: the list of orders the owner allows on that computer. The website should hide the others. The app refuses them anyway, with `ok: false`.
- Taking someone's access away must also drop the orders of that person which have not been sent yet.
