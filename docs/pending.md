# Still to do

## Where the work stopped

- Version 2.0.0 is on `main` but has not been published as a GitHub release.
- The Tune-up page is in. Both themes were looked at for that page only.
- The two pictures in the README show the old look.

## Asked for and still to build, in this order

1. **Hungarian variable names in all the code** (`strName`, `intPlayers`, `blnRunning`), with every file, class and function explained, a style guide in `docs/`, and a check that flags new names without a prefix.
2. **Recommended for this PC** on the Tune-up page: a player limit, tick rate, base limits and a memory restart, worked out from the processor, memory and disk, with the reason for each.
3. **World tools**, a page of its own, where every job works on a copy and makes a backup first:
   - Bring in a co-op world: read the choices in `WorldOption.sav`, ask about the settings only a server has, then write `PalWorldSettings.ini`.
   - Give the co-op host their character back, and turn a server world back into a co-op world.
   - Move a server between Windows and Linux when that changes the players' IDs.
   - Xbox and Game Pass worlds to Steam co-op or to a server.
   - Repair a damaged world: check every file, fix what is known to be fixable, or bring back the newest good copy.
4. A list of features the website may switch off until an account is linked. It starts empty and never covers local features.
5. A report on the community's tools: what each does, the Palworld version it was built for, and what this app uses from it.
6. Pushover, Slack and Telegram, and more bot commands.
7. The clan logo from the website.

## Needs the real thing

- Remote control has been tested against a stand-in website only. The real one is not online yet.
- Waking a sleeping server when someone joins has not been tried with a real player.
- PalDefender and UE4SS have not been installed on a real Windows server from this app yet.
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
- Each extra server runs as its own window and needs its own key.
- Drop orders that are more than a few minutes old, so a computer that was off does not carry them out later.
