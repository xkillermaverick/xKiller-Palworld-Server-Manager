# To-do: xKiller Palworld Server Manager 2.0.0

Everything xKillerMaverick asked for and that is still open, taken from the whole conversation. One line per job, in working order. The Windows Manager has its own list in its own repository. What has not been proven on a real server, and the notes for the website, are in [pending.md](pending.md).

## 1. The code itself

- [x] Hungarian names for every variable (`strName`, `intPlayers`, `blnRunning`). Names that Palworld or the website expect stay as they are.
- [x] Every file, class and function explained in plain words.
- [x] A one-page [code guide](code-guide.md): the prefixes, and where to find what.
- [x] An automatic check that flags a new variable without a prefix.
- [ ] Replace add-ons that have a better or newer alternative. Checked on December 27, 2026: all of them are the newest version.
- [ ] A last pass for bugs, speed and memory, security, design and organization.

## 2. Tune-up

- [x] Find and fix damaged or misunderstood settings, and fill in the file for you.
- [x] Set the tick rate (30, 60, 120) in `Engine.ini`, and compare what each did.
- [x] Paste and copy settings, so no website is needed to make the file.
- [ ] Recommended for this PC: player limit, tick rate, base limits and memory restart from the processor, memory and disk, each with its reason.

## 3. Palworld versions

- [ ] Detect the version of the installed server and of a world, and show both.
- [ ] Offer only the settings, start options and save tools that version understands.
- [ ] Stay on a version: no updates until you say so.
- [ ] Install an older server version on purpose, with a backup first and a clear warning. Players need the same version to join.
- [ ] Be ready for newer versions: unknown settings are shown, never thrown away.

## 4. World tools, a page of its own

Every job works on a copy and makes a backup first.

- [ ] Bring in a co-op world with the choices in `WorldOption.sav`, then ask about the settings only a server has, and save the finished file.
- [ ] Co-op to server, with the host's character, Pals, guild and bases.
- [ ] Server back to four-player co-op.
- [ ] Xbox and Game Pass to Steam co-op or a server, and back where possible.
- [ ] Windows to Linux and back, or from any computer to another, with players' IDs repaired when they change.
- [ ] Convert player IDs, and hand a character over to another account.
- [ ] Link several accounts to one player, with a hand-over when nobody is online. One live character shared by two accounts is not possible.
- [ ] Repair a damaged world: check every file, fix what can be fixed, or bring back the newest good copy.

## 5. Control from elsewhere

- [ ] More Discord bot commands, with new ideas: kick, ban, uptime, graph, leaderboard, world day, postpone a restart, change a preset, check settings.
- [ ] Telegram with the same commands.
- [ ] Alerts by Pushover, Slack and Telegram.
- [x] Product key that links an account and switches on remote control from the website.
- [ ] More than one person on the website, each with their own permissions. The website decides who may do what; the notes for it are in [pending.md](pending.md).
- [ ] Give players items, Pals or experience from the Players page, with a searchable list of names. Palworld has no command for this, so it needs PalDefender, which runs on Windows servers only.
- [ ] Commands typed in the game's chat by admins, such as `!restart 5`, `!backup` and `!save`. Also needs PalDefender, because Palworld does not pass chat on.
- [ ] A switch in the app for each of the seven orders, so the website can never do more than you allow on this computer, and the event log says who asked.
- [ ] A list the website may use to switch off remote features until an account is linked. It starts empty and never covers local features.

## 6. Notifications, crashes and protection

- [ ] Notification center: a bell in the top bar with an unread count, and one list of everything that happened, newest first, grouped by day. Mark as read, and a button that opens the right page.
- [ ] The app's own event log: everything the app did, when, and who asked for it (you, a schedule, Discord, Telegram or the website), and every setting that changed, without passwords. Search, filter by kind and by day, and save it as a file. The notification center reads from it.
- [ ] Crash detective: after a crash, collect what the system knows and explain it in plain words. It reads Palworld's own crash folder and log, the Windows Event Log and error reports, the Linux journal and out-of-memory kills, and Mac crash reports.
- [ ] Protection watch: informs, and never turns the server off. It looks for password guessing, strangers on the REST API and RCON ports, floods of connections, changed or unknown program files, programs started by the server, unknown mods, players with impossible values, and settings that leave the server open. A scan with Microsoft Defender or ClamAV when one is installed.

## 7. Looks

- [x] New look with landscapes, own artwork, accent colors, light and dark.
- [x] Notices mouse, touch or keyboard and changes size by itself.
- [ ] Check every page and pop-up in light mode, with touch sizes and in a small window.
- [ ] The clan logo, refreshed from the website.
- [ ] New pictures for the README.

## 8. The community's tools

- [ ] A report on each tool: what it does, the Palworld version it was built for, whether it is alive, who took it over, and what this app uses from it. Old and abandoned tools are included for their ideas.
- [ ] Include xKillerMaverick's own archived PalworldSaveUtilities.
- [ ] Go through the list once more for good ideas that are still missing here.
- [ ] Check every license, and credit everyone whose work is used. Andrew1175's credit and his beer link stay.

## 9. Release

- [ ] Automatic checks green on Windows, Linux and macOS.
- [ ] Write down the lowest supported systems. Windows 7 cannot run this version of the app.
- [ ] Changelog, README and pending.md up to date.
- [ ] Publish release 2.0.0.

## Not for this release

- An EXE for Windows, built so that antivirus programs have no reason to complain.
- A new version in C#. This is meant to be the last one in Python.
