# Still to do

## Where the work stopped

- The new look is in: icons in the menu, settings grouped in panels, and empty lists that say what to do next.
- It was looked at in the dark theme. The light theme and the pop-up windows still need a look, and the two pictures in the README show the old look.
- Version 2.0.0 is on `main` but has not been published as a GitHub release.
- The automatic checks on macOS had not finished when this was written.

## Needs the real thing

- Remote control has been tested against a stand-in website only. The real one is not online yet.
- Waking a sleeping server when someone joins has not been tried with a real player.
- PalDefender and UE4SS have not been installed on a real Windows server from this app yet.
- The Discord bot, email and phone alerts have been tested with stand-ins, not with real accounts.

## Ideas that are not built

- An EXE for Windows. An unsigned one can still show a SmartScreen warning.
- An own save editor. PalworldSaveTools does this today.
- Passing chat between the game and Discord.
- Other languages.
- A check from outside that the game port is open.
- Browsing Nexus Mods from the app.

## For the website

- The app ignores `sign` for now and checks `sha256` instead.
- The website has to offer version 2.0.0 or later, or the app sees nothing new.
- The Windows package needs the EXE build. Until then the app points to the download page.
- Each extra server runs as its own window and needs its own key.
- Drop orders that are more than a few minutes old, so a computer that was off does not carry them out later.
