# To-do: xKiller Outpost

Everything xKillerMaverick asked for and that is still open, taken from the whole conversation. One line per job, in working order. The Windows Manager has its own list in its own repository. What has not been proven on a real server, and the notes for the website, are in [pending.md](pending.md).

## 1. The code itself

- [x] Hungarian names for every variable (`strName`, `intPlayers`, `blnRunning`). Names that Palworld or the website expect stay as they are.
- [x] Every file, class and function explained in plain words.
- [x] A one-page [code guide](code-guide.md): the prefixes, and where to find what.
- [x] An automatic check that flags a new variable without a prefix.
- [ ] Replace add-ons that have a better or newer alternative. Checked on December 27, 2026: all of them are the newest version.
- [x] Themes and designs of the log as a gallery on the website (`#/devices/designs`): people look at them there and send in their own. Here the lists say which one is from the website (DLC), for whoever is signed in: the log, and Settings, Appearance, Colors (`themefile.gallery`). A used theme is kept as a file, so the control panel can use it too.
- [ ] A last pass for bugs, speed and memory, security, design and organization.

## 2. Tune-up

- [x] Find and fix damaged or misunderstood settings, and fill in the file for you.
- [x] Set the tick rate (30, 60, 120) in `Engine.ini`, and compare what each did.
- [x] Paste and copy settings, so no website is needed to make the file.
- [x] Recommended for this computer: player limit, tick rate, base limits and memory restart from the processor, memory and disk, each with its reason. After ten minutes with players it uses what the server really needed.

Settings from elsewhere, for 3.2.0. Asked for on December 28, 2026.

- [x] Bring in an old settings file in one step: old names and values are updated, what the game no longer has is named, and what is new stays as it is. Name, passwords and ports only when they are wanted.
- [x] The same from AMP's own file, from a preset and from a co-op world.
- [x] AMP writes the settings file again at every start, from its own copy. So every change made here goes to AMP too, and waits when AMP cannot be reached (`core/ampsettings.py`). Tried with a stand-in, never with a real AMP: the names of its settings are found by their last part.
- [x] Take the settings over from AMP, and send all of them to AMP (World settings, the menu with the presets).
- [ ] The same for a server that AMP does not run yet.
- [ ] World settings of a server on another computer, through AMP.
- [ ] The same for the list of mods, which AMP writes again as well.

## 3. Palworld versions

- [x] Detect the version of the installed server and the one a world was last played with, and show both.
- [x] Offer only the settings that version understands (`WorldConfig.settings`): what neither the server's own example file nor the world's file has is left out, in the app and on the control panel.
- [x] Stay on a version: no updates until you say so.
- [x] Keep the version before each update, and go back to it, with a backup first and the world of that time when you want it. A change that breaks off is undone.
- [x] Older versions from Steam, which only gives them to an account that owns Palworld. The password is typed at Steam's own program. Not tried with a real account.
- [x] Be ready for newer versions: unknown settings are shown, never thrown away.

## 4. World tools, a page of its own

Every job works on a copy and makes a backup first. All of it has been tried on real worlds, but not yet inside the real game or with a real Xbox app.

- [x] Bring in a co-op world with the choices in `WorldOption.sav`, then ask about the settings only a server has, and save the finished file.
- [x] Co-op to server, with the host's character, Pals, guild and bases.
- [x] Server back to four-player co-op.
- [x] Xbox and Game Pass to Steam co-op or a server, and back where possible.
- [x] Windows to Linux and back, or from any computer to another, with players' IDs repaired when they change.
- [x] Convert player IDs, and hand a character over to another account.
- [x] Link several accounts to one player, with a hand-over when nobody is online. One live character shared by two accounts is not possible.
- [x] Repair a damaged world: check every file, fix what can be fixed, or bring back the newest good copy.
- [x] Clean saves: what was added before or after the save is cut away, and the world stays the same to the last byte. A program beside the saves goes into the closed folder. A save cannot run by itself, so this is about what could be hidden in one, and about files other tools damaged.
- [x] Go back to an older copy whole, from this app's backups or the ones the game makes. The copy is tried before the server is stopped.
- [x] World check at every start, off until turned on: a damaged world is repaired first, and the server stays off when nothing helps, because Palworld would begin a new world.

## 5. Control from elsewhere

- [x] More Discord bot commands, with new ideas: kick, ban, uptime, graph, leaderboard, world day, postpone a restart, change a preset, check settings.
- [x] Telegram with the same commands.
- [x] Alerts by Pushover, Slack and Telegram.
- [x] Sign in with an xKiller account in the browser, or with a pair code on another device, without this app seeing the password.
- [x] Product key: a commercial license, entered under About.
- [x] Licenses for good and with a limit, and an offline mode that never contacts the website.
- [ ] More than one person on the website, each with their own permissions. The website decides who may do what; the notes for it are in [pending.md](pending.md).
- [x] Give players items, Pals, experience or technology points from the Players page, with a searchable list of names. Palworld has no command for this, so it needs PalDefender with its private line, which runs on Windows and Linux servers. Also on the control panel and through the bots (`give`, `give_pal`, `give_xp`). Written after PalDefender's documentation and tried with a stand-in only.
- [x] The app's own command module: approved players type `!restart 5`, `!backup` or `!save` in the game's chat. It reads the server's own log, so it needs no mod and works on every system. Each person has their own permissions.
- [x] A switch in the app for each of the seven orders, so the website can never do more than you allow on this computer, and the event log says who asked.
- [x] A switch on the website for every optional feature, for apps that are not activated. All start as on, so nothing is limited.

## 5b. Many servers and linked managers

Free for everybody, also for somebody with ten servers of their own. Each server still has its own window. Tried between two copies of the app on one computer, not yet between two real ones.

- [x] A Servers page with every server this app knows, on this computer and on others: state, players, speed, memory and what is planned next.
- [x] Pick one, several or all of them, then start, stop, restart, update, back up or send a message. Groups with names of your own.
- [x] Link two managers with a code. The connection is direct and encrypted, off until both sides agree, and either side can end it.
- [x] Permissions for each link: what the other manager may see and do here. Forcing a server to close is a right of its own, and folders stay with the computer the server runs on.
- [x] Take turns: one after the other, or a few at a time, and the next one waits until the last one is back and answers.
- [x] Shared bans, for the servers you choose.
- [x] Shared invited players, for the servers you choose (Servers, More). The control panel has the list too: Players, Invited.
- [x] Copy world settings from one server to others, showing the differences first. Names, ports and passwords stay as they are.
- [x] Copy the speed settings and mods the same way (`core/linked/copying.py`, `core/modstore/packing.py`). Mods that only the other server has stay. UE4SS and PalSchema do not go along; each server installs them itself. Only for linked managers, never for customers. A mod a running server uses is only replaced after that server was stopped.
- [x] Move a world from one linked server to another (Servers, Move the world; `core/linked/moving.py`): settings and mods first, then one short stop. When something goes wrong, the old one opens again.
- [x] Keep backups on another linked computer: that is what a spare server does.
- [x] When a computer goes silent, the others say so.
- [x] Start the world of a silent computer somewhere else from the newest copy (Servers, Spare server; `core/linked/spare.py`). Off until somebody chooses after how many minutes. It only happens when the first server was open when it was last seen, and when this computer reaches the internet itself. The first one is closed when it comes back, and its world is moved back by hand. Tried between two copies of the app with stand-in servers.
- [x] One place for the alerts and the event log of all of them (Servers, Events of all servers; `ui/allevents.py`). An alert of another server goes out from here and does not become an event of this one, so two managers that do this for each other never go round in circles.
- [x] People with their own servers: an account can be kept to the ones you choose.

## 5d. Servers of other games

What Command learned about them, brought here (`core/games`, `core/parts/games.py`, `ui/pages/games.py`, `ui/gamewindow.py`, `core/site/answers/games.py`). The list is made with `tools/build_games.py`.

- [x] 339 games with their ports, settings, files and start lines. 168 can be fetched on Linux, more on Windows; the others are taken over from their folder.
- [x] Steam, Steam with an account, GitHub, the makers' pages, Java, .NET, and Minecraft from Mojang, Paper and Fabric.
- [x] Start, stop, crash restart, daily restart with a countdown in the game, a console, players, kick and ban, Workshop items.
- [x] Backups in a quiet moment, and a look at the world after a crash before the game opens it.
- [x] The same on the control panel, without what could open the computer: folders, ports, and free words of a start line.
- [ ] Try the ten best known ones for real, on Windows and Linux. Here only a stand-in ran (`tests/standin_game.py`), and the downloads of six makers.
- [ ] The old servers of Halo on Windows: their console is read and typed into (`core/games/console.py`), which was never tried on a real one.
- [x] A server that opens a command line or a program somebody brought is ended at once (`core/games/warding.py`). For Palworld the protection watch only tells it until now.
- [x] Signs of cheating out of the log and the anti-cheats of a server (`core/games/signs.py`): told, and with a kick or a ban when somebody wants that. The rules come signed from the website, never from this public code.
- [x] How many stones somebody mined for each diamond (`core/games/mining.py`, the limits come with the signed rules), and the same address as somebody who is banned (`core/games/neighbours.py`; 23 games write addresses into their log).
- [ ] The shared list of cheaters on the website. It is for people with an account there, and this app has no sign-in to the website.
- [x] What two kinds of Halo servers tell over their remote control by themselves: OpenCE and Project Reclaimer (`core/games/listening.py`). Tried with a stand-in, never with a real one.
- [x] A rank from 1 to 50 for each server of a game that tells points (`core/games/rating.py`). It goes up and down after each round, counted the way Halo 2 did. Halo 1 tells its points through its old question, Halo Online on its own page, OpenCE and Project Reclaimer to whoever has the password (`asking.py`, `talking.who`), and the old server of Halo 2 only on its own scoreboard, which `halo2.py` reads in the memory of the program. Other games of Steam and Quake get one too.
- [x] One rank on all servers of a game (`core/games/ranks.py`), like a matchmaking rating that follows a player: on this computer, and with an xKiller account on the other computers too. Servers the clan shows in its Arcade share the rank of the clan. The website adds up what each computer tells (its own `routes/mmr.php`).
- [x] The host says which ranks may play (`core/games/manners.py`), and for how many rounds somebody new may, whose rank says nothing yet. Told, warned, kicked, or banned until the rank fits. The app keeps that ban itself: whoever comes back is sent off at once, so nothing stays behind in the list of bans of the game.
- [x] Everything about it is in one list (`core/games/houserules.py`), from which the tab Rules and the control panel draw their forms: also how the rank counts, and what the app says in the game, with gaps such as {player}, {rank} and {address}. The address of a player is no such gap, because everybody reads these sentences.
- [x] A server of another game on xkillerclan.com (`core/parts/remote.py`), after one switch under its details: how it is, its ranking, and start, stop, restart, update, back up and a message from there. Staff of the website can show the ranking in the Arcade, and a member's gamertag then has the rank from there.
- [x] Project Cartographer: ranked like the server of 2007, and the rank the game itself shows stands beside ours ("In-game rank"), where the server has one (`halo2.py`). Found in the clan's old tools: the same record, in the game and in the server.
- [x] What is known elsewhere about a player (`core/games/profiles.py`): the Steam account in the line of the log, then hours and kills from Steam for any game, and the level from FACEIT for Counter-Strike 2. Free keys of the host, one question after the other, each again after three days at the earliest, only numbers are kept. Only those of the very game a server runs count for its rank; a collection (the Master Chief Collection) and add-ons (FiveM) have hours of other games, which `ELSEWHERE` leaves out, and the three other games somebody plays most are only shown. Minecraft and 7 Days to Die tell the level of a character themselves. Somebody new begins with a guess out of that, at most rank 30, and stands below everybody who really played.
- [x] A label for what somebody plays on, out of the same line: PC with the shop, Xbox, PlayStation, Nintendo Switch. An Xbox account alone is no sign of it, because in Minecraft everybody has one.
- [ ] The answers of Steam and FACEIT were never seen here with a real key, and the lines of games with crossplay only as their patterns describe them.
- [ ] Ranks of games that keep them to themselves. Activision lets nobody read profiles and had websites shut down for it. Microsoft, Sony, Nintendo, Epic and EA only answer the makers of a game. N/A until one of them opens a door.
- [ ] The same about players of Palworld, on the page Players.
- [ ] The scoreboard of Halo 2 was never tried with a real `h2server.exe`: nobody here has one. The places come from the clan's old server tools. If another version keeps it somewhere else, nothing is shown, and only the level counts.
- [x] A ranking for each server (`core/games/ladder.py`): time, rounds, wins, points and a level from 1 to 50, out of what the game answers (`core/games/asking.py`: Steam, Quake and Halo 1 tell points, the last two also the ping, Halo the team). Export, starting over, and new levels said in the game. The idea is from the old tools for Halo 2 servers.
- [x] House rules (`core/games/manners.py`): a high ping, standing idle, making the teams uneven, and people whose coming is told. Told, warned, or warned and then removed. Tried with a stand-in, never with a real game.
- [x] A player asks in the chat of the game for their own rank: !rank. 79 games tell their chat in the log, OpenCE and Project Reclaimer over their remote control.
- [x] An assistant in the chat (`core/parts/assistant.py`, `core/thinking.py`): "Joyeuse, ..." or !ask, in Palworld and wherever a game tells its chat and can say something. Only commands, when called by name, or natural talk (`Talk`: the last lines with numbers instead of names, a short wait after each line, and the sign - for nothing to say), for all servers or one (`AssistantSettings.strWhen`, `GameServerSettings.strAssistant`). Joyeuse on the website, a program at home, or a service with the host's key. It is told only what everybody may know, and has no way to do anything. Never tried with a real key or a real game.
- [x] Chat Guard (`core/chatguard.py`), asked on January 1, 2027, 23:11 to 23:15: the assistant builds nothing for anybody and falls for no tricks. `before` turns down work (websites, code, homework) and tricks (its rules, passwords, rights, hacking) without asking a model, so it costs nothing. `after` looks at every answer: code, lists, long texts, its own order. `without_links` takes out addresses the host did not give it. Three times turned down means ten minutes of silence, and one person gets at most half of the hour. It has a switch (00:48): without it only the order for the model counts, and "Have things built" is a permission of its own. In all languages the model has the same rules; the lists know how to ask in English, Spanish, German, French, Portuguese, Russian, Japanese, Chinese and Korean.
- [x] Several AIs, a personality and permissions, asked on January 2, 2027, 00:31: `AssistantSettings.lstMinds` is the order in which they are asked (`Assistant._turns`; whoever did not answer comes last for five minutes), and keys are typed in here. Signed in, the website answers with a number of questions a day for each rank, which Apex sets there; `remote.Allowed` shows what is left. `persona.py` has the personalities and the nine permissions, each for everybody, people with a role, or nobody. All of it for everywhere, or for one server under Rules (`houserules.RULES`), so the control panel has that too. Orders ("Joyeuse, restart the server") are off at first and become the bot's own command.
- [x] Downloads by themselves, asked on January 2, 2027, 04:24 ("how many of those can you turn into automatic?"). Of 54 that were Manual on Windows 13 are left, and 8 on Linux. Then GitHub really fetched every server that Steam does not have, and 30 that had said "Automatic" never arrived complete: all repaired. The steps stand in `games.json.xz` and are written by `devtools/games/automatic.py` of the private repository. New kinds of steps in `core/games/fetch.py`: `list` (a launcher's list with checksums, for Plutonium), `steam` (files of the own game), `move`, and a page behind a page. `core/games/opening.py` opens installers, disc images and app images with 7-Zip and starts none of them. `gh workflow run real-fetch.yml` tries all of them for real.
- [ ] Still Manual, and why. Belongs to Microsoft: Halo PC, Custom Edition, Halo 2 in both ways, Halo Online. Its maker wants a sign-in: Path of Titans, Space Engineers 2 (SE2 Online), Tachyons, Mesorift Survival. Its website asks if a person is there: RAGE:MP. Has to run a program of its maker while it installs: Renegade X, LeviLamina, Spellmasons, Endstone, Urban Terror. That last group can become automatic on a computer where somebody watches the first try.
- [x] The chat of Halo PC and Custom Edition through SAPP (`core/games/sapp.py`, `assets/outpost.lua`), asked on January 2, 2027, 03:30 ("all the features that you can't do right now, fix them"). Only what is said to everybody, in a file of its own, because a line on the console can be faked. Run in a real Lua 5.1 with a stand-in for SAPP, never in SAPP itself.
- [x] An add-on program beside a server (`core/games/helper.py`), for "if a custom app is added to the server tool for Halo 2, then it can spawn in other AIs and you can at least control the number".
- [ ] That add-on for Halo 2 itself: puts the characters a map has built in (Turf: an Elite) into a round, so many as it is told. It has to call the server's own functions, so it is written and tried beside the real h2server.exe of the owner. Only for one's own server.
- [ ] The chat of the old Halo 2 server. Its console shows none as far as anybody knows; a log of one evening would tell, or its memory, where `halo2.py` reads the points.
- [ ] Kick and ban by name for Halo 2 Recomp: its own web page can do it, and nobody has described how that is asked.
- [x] The tab Maps for nine servers of Halo (`core/games/rounds.py`, `ui/gamemaps.py`). The settings spoke of a page Maps that only Command had, and the maps of Halo 4 could not be set at all. Files as SAPP, Halo 1, Halo 2, Project Reclaimer and Halo Online want them, settings for OpenCE and Halo 4; what the app does not know in them stays. Never tried with a real server. Left: how often a game comes, game types of one's own for Halo 2 (both in Command).
- [x] The campaign together on Project Reclaimer: one setting with the 58 missions of five Halos, and the difficulty (projectreclaimer.dev/docs/hosting/campaign-servers.html). A rule of a sheet can now name a setting it excludes or needs, because that server does not start with a campaign and a playlist or bots. Left: Firefight, skulls and the other modifiers.
- [x] Halo 2 Recomp, asked on January 2, 2027, 03:00 ("adding support for all the community things, for Halo, is good, especially if they're server things"): `halo-2-recomp` in the list of games, from the description and the names of the settings of github.com/dalves408/halo2-recomp (GPL, no code taken). Windows only, and the host gets it from its maker and sets it up with their own disc. `Game.needs` says what players need, for every Halo. Three servers start with h2server.exe, so a file beside it (`beside`) tells them apart. Never tried with the real one. Left: kick and ban there want a number and not a name; Linux, where it is an AppImage; who is there only stands on its own page.
- [x] Homework, exceptions, and pictures and videos, asked on January 2, 2027, 00:56 to 01:05. Chat Guard knows two kinds of work (`chatguard.May`). Building makes something finished: code, websites, pictures, videos, music. Homework only explains, also how code is made (`TUTOR`), and `without_code` takes a finished piece out of the answer. Exceptions have two slots: `strFreeRank`, from a rank on the website, and `strFreeRole`, for everybody who may do at least as much as a role here. Both only count with an account that the game tells. The website is asked for the rank only when somebody wants work done, answers yes or no, and only for players who allowed the question there. Tricks stay closed for everybody. Nothing here can make a picture or a video yet: an AI in the chat only writes.
- [ ] The page Assistant on the control panel. There only the choices of each server are, under Rules.
- [x] A note to the own account (23:14: using the account is not building): !note, or "Joyeuse, send that to my account". Fixed code, no model, and only for whoever the game itself vouches for (`profiles.proven`, Palworld). The website keeps it when Steam is linked and notes are on there. Never tried with the live website.
- [ ] A note to an account of the control panel too, for players who have one there: it knows no game accounts yet.
- [ ] An AI that plays along as a player. Asked on January 1, 2027, 23:12; not decided. Minecraft Java first: a server-side player (the idea of Carpet's `/player`, and AIBot, MIT) or a bot that joins (Mineflayer, MIT). Only fixed actions, never code that a model wrote, and always marked as a bot. Before that, one place for the bots that 30 or so games bring along. Hosts such as Aternos forbid players that are none.
- [x] The bot's commands in the chat of other games (`core/parts/chat.py`). More than asking needs a Steam account that the game itself writes beside the message (`profiles.proven`).
- [ ] The chat of Rust, FiveM, Minecraft Bedrock and the old servers of Halo: nobody here knows yet how their consoles write it.
- [ ] The assistant answers only whoever asked, where a game can write to one player.
- [ ] !rank on the old servers of Halo 1 and 2 and on Halo Online. Nobody here knows yet how their consoles write the chat.
- [ ] What else the old tools had: other names of the same player, a ban for a whole clan by the tag in the name, and different messages in the lobby and after a round.
- [x] What the other projects have, asked on January 2, 2027, 04:35 ("check for GitHub projects for all the other games too, max out the support features"). Looked at the panels for Zomboid, ARK, Minecraft and Palworld, AMP, WGS and LinuxGSM. Built from that, each its own code: buttons for the game (`do` in the list of games, written by `devtools/games/commands.py` of the private repository), sleep and wake (`core/games/care.py`, `door.py`), new versions and other versions at Steam (`care.py`, `steamcmd.branch_words`), copies (`Games.copy`), a game of one's own (`catalog.own`, `ui/owngame.py`), a ban everywhere (`Games.spread`), why it ended (`reasons.py`), collections (`workshop.py`, really asked Steam).
- [x] Once more through everything he sent, asked on January 2, 2027, 04:32 ("make sure you used all the files I uploaded to the max"). Four ideas were still unused: the script for votes by players (`core/games/votes.py`), the page with the state of a Halo server (`games` in `core/site/design`, for every game), the list of bans with reasons (`GameServer.banned`, for every game), and scripts of SAPP that are turned on and off (`core/games/sapp.py`, among the mods).
- [x] Votes in Palworld too (`PalworldPlace` in `core/parts/chat.py`), only about removing somebody.
- [ ] Of that, never tried for real: sleep with a real game and a real player, `-beta` with a real SteamCMD, and the buttons in the games themselves. They come from the description of each game.
- [ ] What those projects have and this does not: an editor for any file of a server with its history (here the folder opens, and the control panel does not get it on purpose), a page for everybody with how the servers are (xkillerclan.com shows that), a graph of the busiest hours for other games, and servers of ARK that belong together set up in one go (the setting "Enable Cluster" is there).
- [x] The timetable, with messages and commands again and again. An entry says for which server it is.
- [x] The bots: `games`, `game` and `game_say`, on Discord, Telegram and in the chat of Palworld.
- [x] A channel on Discord for each server: what happens there, the chat of the game (79 games tell it in their log), and back into the game (81 games have a command for that). It needs the Discord bot.
- [x] Mods (`core/games/mods.py`, one file for each website in `core/games/stores`): Minecraft from Modrinth, Rust from uMod, and Valheim, V Rising, ASKA, Sons Of The Forest, Sunkenland and Holdfast from Thunderstore, with what they need and with updates. Factorio has its folder.
- [x] The loaders themselves (`core/games/loaders.py`): BepInEx, Carbon and Oxide. Each website and each loader was really fetched on January 1, 2027; no game was started with them. On Linux only Valheim and Rust, because the other packages have no library for it.
- [ ] Oxide for a version of Rust that came today: the app puts the newest Oxide back after an update of the game and cannot know if it fits already.
- [x] A memory limit and processor cores for each, and servers that are on this computer already are found (`core/games/finding.py`).
- [x] A sandbox: on Linux it sees only its own folder, on Windows it can start no other program (`core/games/fence.py`).
- [ ] On Windows, a fence for files too. The one of Palworld (`ways/lowrights.py`) has no way to type into the server.
- [ ] On Windows, typing to a server that started before the app was opened again. Games with a port for commands can do that already.

## 5c. Made for a business

For people who look after servers for others. The ideas come from what [TCAdmin](https://www.tcadmin.com/features/), [AMP Enterprise](https://cubecoders.com/AMPNetworkEdition) and newer panels sell to hosting companies. Each part is a switch of its own, off until somebody turns it on, and has a name the website can use. Needs 5b and the control panel first.

Customers

- [x] Each customer signs in to the control panel and sees only their own servers. They can invite friends and choose what those may do. In 3.0.0.
- [x] Limits for each customer: players, people they can invite, and a last day.
- [x] More limits for each server: memory, processor, disk space and number of backups (Customers, Edit, More limits; `core/allowance.py`). The server keeps to them by itself. Backups somebody asked for are never deleted for it: then no more can be made by hand, and it is said. Shops send them too.
- [x] Pause a customer in one step and bring everything back in one step.
- [x] After a cancellation the customer can still sign in and download the world for a number of days (Customers, Download the world after the end). A backup is made when the server is paused. It is not deleted afterwards; the owner removes the customer.
- [x] Staff can look at the site the way a customer sees it, to help them: Customers, View as. Nothing can be changed meanwhile, and the event log says so.

Selling

- [x] An interface for shops with its own keys: create, pause, resume, change and remove. The same order never gets two servers. Also Stripe directly. Not tried with a real shop. See [shop.md](shop.md).
- [x] Signed messages to other systems when a server starts, is paused, goes down, or has a new backup: Alerts, Other service, with a signing key. See [shop.md](shop.md#messages-to-your-own-system).
- [x] A module for WHMCS. Not tried inside a real WHMCS.
- [x] Modules for Paymenter, Blesta and WemX (`shop/`). Tried with a stand-in of each shop only.
- [x] Templates: every server is one. Servers, Add server, "A copy of this server" makes another one with the same mods, settings and limits, a new world and free ports (`core/another.py`). Not yet: on another computer, and by itself when the shop has no server left.

Running many

- [x] Download a game update once and give it to every server on the computer. The others copy the game's files from the first one that has them, put them in place at once, and Steam still checks them. A new server starts that way too, and so does the copy for a test. What a test on a copy downloaded is used for the real update as well (`versions.set_aside`), so Steam sends it only once.
- [x] Try an update on one server first, and go on with the others only when it stayed healthy. It goes back by itself when it did not (Servers, pick several, Update; `_first` and `_watch` in `core/linked/turns.py`). Not yet: servers that update by themselves do not wait for the first one.
- [x] Backups on S3 storage or in a WebDAV folder (`core/away.py`), with a number that stays there. One that comes back is opened first. Not over SFTP.
- [x] Move a server to another computer with one short stop, see 5b. Tried between two copies of the app with stand-in servers, not yet between two real computers.
- [x] Room left: how many more servers fit on each computer, measured from what the ones there really use (Servers, Room left; `sizing.room_left`).
- [x] Numbers for Prometheus and Grafana (`core/site/numbers.py`): `/metrics` on the control panel, with a key that is made when it is turned on under Remote control, People. "Copy the settings" gives the lines for prometheus.yml. Never tried with a real Prometheus.

Looking professional

- [x] Own logo, name and links on the control panel and its sign-in page, free for everybody (the logo at the top left, Logo and name). With a commercial license also in the window, on the start screen of the app and on the loading screens of both websites, which say xKiller Clan otherwise (`core/brand.py`, `core/preloader.py`). Colors and an address of its own were there before.
- [x] The logo as a button: the other servers, the pages on a phone, the websites and the links behind it.
- [x] Emails to customers in own words: welcome, new password, ends soon, paused and back again (Customers, Emails to customers; `core/business/mail.py`). Off until somebody turns it on. Tried with a stand-in mail server only.
- [x] A public status page with planned maintenance: the element "Time online" of the website shows a bar for each day and when the server closes for work.
- [x] A monthly report for each server: time online, players, restarts, backups, what broke and what was done (`core/online.py`; Console, Report, and the page Report on the control panel, which can be printed). Customers see the one of their own servers. It is not sent by email.
- [x] Sign in with the company's own accounts (OpenID Connect; `core/site/company.py`, [company-sign-in.md](company-sign-in.md)). Free for everybody. Tried with a stand-in only, never with a real company.
- [x] The event log as a file for an accountant or a dispute: a file for each month, drawn with a design that the website can renew, and as text or table from the page.

Events and schools

- [x] Sessions: Backups, "Starting world" on any backup, then the timetable: Start the server, Stop the server, and Put the starting world back. How each session ended is backed up first. Not for cafés: Palworld's own agreement rules them out.
- [x] Set up many computers from one file, without a window (Servers, Setup file, and `--setup FILE`; `core/service/setupfile.py`, [container.md](container.md)). Tried with a stand-in for Steam, never on many real computers.

Next level: things no other panel does

This app already reads saved worlds, explains crashes and measures what a server needs. These build on that. None of it is locked.

- [x] Test an update on a hidden copy of the server, with its world and mods: does it open, how fast does it run, which mod breaks it. Free for everybody. In 3.0.0.
- [x] The same test for a new version of a mod (Mods, Find, "Test new versions first"; `_try_mod` in `core/engine/trying.py`).
- [x] Bring back one player: one character with Pals and items out of an older copy, without setting anybody else back (`core/worlds/recall.py`; Save editor, Player, and in the control panel). A Pal or a weapon that is somewhere else now is not made twice. Pals in bases, the Dimensional Pal Storage and players who are not in the world any more are left out. Tried on real worlds, not yet opened in the game.
- [x] Customers bring back a player themselves: Backups, Choose a player. Whoever may restore backups may do it; without the save editor only so often a week (Remote control, People). Not from the window, and not yet with a limit for each customer.
- [x] A help desk that answers first (Control panel, Help; `core/helpdesk.py`): the app looks at the server, offers the repairs it knows and explains the rest in the language of whoever looks. Only what is left becomes a question, with all the facts in it. The owner gets an alert. Whoever asked sees the answer on the page, there is no email for it.
- [x] A spare computer, see 5b.
- [ ] Servers move by themselves to a computer with more room, at night and while nobody plays.
- [x] What each server costs and earns: rent and electricity of its computer, shared by the processor and the memory it really used in seven days, beside its price (Servers, Costs and earnings; `core/linked/costs.py`). Servers of other games on the same computer are not counted yet.
- [x] A promise that can be proven: choose the time online you promised under Console, Report. The report says what broke it and how much time is owed. There is no amount of money, because the app does not know prices.
- [x] Two people for dangerous things, off until the owner wants it (Remote control, People): going back to a backup of a world or a website, removing people or customers, and emptying the bin wait on the overview until somebody with the same right agrees. A new account can only agree a day later. The save editor and what is done in the app itself do not wait.
- [x] An event log where every change shows (`core/eventfile.py`). Each line of the files has a seal that holds everything before it, and the app says when one is broken.
- [x] Whoever writes all later seals again as well is found too: alerts on Discord and by email carry the newest seal, and Console, Events compares one (`eventfile.witnessed`).
- [x] Seasons: a start and an end, a table of the best players and guilds taken from the world, and an archive of the old world to visit.
- [ ] One look for each brand: several sites from one installation, each with its own name, address and design, and without a word about this app.

## 6. Notifications, crashes and protection

- [x] Notification center: a bell in the top bar with an unread count, and one list of everything that happened, newest first, grouped by day. Mark as read, and a button that opens the right page.
- [x] The app's own event log: everything the app did, when, and who asked for it (you, a schedule, Discord, Telegram or the website), and every setting that changed, without passwords. Search, filter by kind and by day, and save it as a file. The notification center reads from it.
- [x] Crash detective: after a crash, collect what the system knows and explain it in plain words. It reads Palworld's own crash folder and log, the Windows Event Log and error reports, the Linux journal and out-of-memory kills, and Mac crash reports.
- [x] Protection watch: informs, and never turns the server off. It looks for password guessing, strangers on the REST API and RCON ports, floods of connections, changed or unknown program files, programs started by the server, unknown mods, players with impossible values, and settings that leave the server open.
- [x] Protection for everything, not only the server's programs: world settings, PalDefender, bans, the world, its backups, the control panel with its accounts and plug-ins, and the app's own files, settings and passwords. The page Protection shows each part and whether it is on.
- [x] The watch knows what the app changed itself, so it only speaks up about what nobody can explain.
- [x] Virus scanner: Microsoft Defender, ClamAV or both on Windows, and ClamAV on Linux and Mac. ClamAV works as the portable version this app sets up by itself and as the installed one. Each scanner has its own switch, so people use one, both or none. Shows which ones are installed, and helps to install ClamAV. When the two disagree about a file, it is held back and shows what each one said. Every mod, add-on, download and uploaded file is checked before it is used, and the server folder on request or on a schedule. Suspicious files are held back in a closed folder, never deleted without asking, and can be let through. Optional, with your own key: a look-up at VirusTotal by the file's fingerprint only, so the file itself is never sent. Off until you turn it on.

- [x] The app's own protection features for every system, without PalDefender: invited players only, name and word filter, chat limits, bans with an end time, one ID online twice, impossible levels and speed. It informs, and acts only where you allow it.
- [ ] Impossible Pals: the server does not tell other programs which Pals a player has, so this has to be read from a saved world.

## 7. PalDefender

- [x] The core: install, update and remove on Windows and Linux, read and change all 107 settings, keep the ones the app does not know, repair a damaged file, and let changes work at once.
- [x] A page for its settings, like the ones for the server and the engine, with search.
- [x] Who does what: greeting, invited players only, chat, Discord messages and private answers are done by the app or by PalDefender, never by both.
- [x] Warnings for settings that would lock everyone out or work against each other.
- [x] Say before installing it what it sends to its makers.

## 8. Your own control panel

- [x] A control panel served by the app itself, for people who do not want to use xkillerclan.com. Off until you turn it on.
- [x] The site's pages: state, players, console, messages, saves, updates, world settings, mods, backups, files, events and graphs. They fit a phone.
- [x] Schedules on the site: when it restarts, backs up and sends its messages (page Timetable).
- [x] Sign-in with accounts, permissions for each person, two-step codes, and a list of who is signed in.
- [x] Protections: slow-down after wrong passwords, strict browser rules, HTTPS, this network only at first, and a record of every action.
- [x] Protection engine for the site: blocks password guessing and floods, traps that only bots fall into, allow or refuse by address, by country behind Cloudflare, and a clear record of what was stopped.
- [x] Files from anywhere: browse, upload, replace, rename and remove files, with a recycle bin and a copy of what is replaced.
- [x] The host picks the folder that may be reached, and nothing outside it can be. No folder picked means no file access. Whole drives, system folders, the home folder and this app's own folder with its keys are refused, and so are links that lead out of the folder.
- [x] Separate switches for looking, uploading and removing, a size limit, and programs and scripts refused unless the host allows them.
- [x] Every part of the site has its own switch, starts off, and follows each person's permissions.
- [x] Roles people make themselves: ready-made ones to start from (viewer, moderator, admin, owner), each right on or off, and own names for them. The same lists count for the site, the bots and chat commands.
- [x] App to app: this app on your own computer connects to this app on the server's computer, and then has full control, also of the program itself. Without the app over there, only what the game allows from outside is shown, and force-closing, files, installing and updating are hidden.
- [x] The site's own name, picture, color, welcome words and landscape, which pages it has, and how strict it is.

Files from outside. Asked for on December 28, 2026.

- [x] Every file somebody brings in is looked at first: is it whole, is it what its name says, is it safe. `tests/test_bad_files.py` brings nine kinds of bad files to each of fifteen places, and every one is refused in words. All zips are opened by `files.open_zip`, so a damaged one always ends as the same mistake. A new place belongs into that test.
- [x] A damaged backup is not simply refused. Backups, Check offers to save what can still be read as a new one, and says what is lost (`core/mending.py`). It also works when the file was cut off. A file with settings already listed what it could not use.
- [x] The same for a damaged zip with a world in it that is no backup of this app (Worlds, A zip), and for backups in the control panel, where each one has Check now. A zip is read to its end when it is chosen. The game's own older copies inside a world are never taken for the world.
- [ ] One window for all of them, so it always looks and works the same.

The website on rented web space, for 3.3.0. Asked for on December 28, 2026.

- [ ] Find out what ordinary web hosting allows and forbids: PHP versions, database, how long a page may run, scheduled jobs, connections that stay open, and which orders their firewalls block.
- [ ] The website and the control panel as a folder to upload, made with PHP and a database, for people who do not reach the server's computer directly. The app calls the site, never the other way around, so no port has to be opened.
- [ ] What such a host cannot do is replaced by something slower or hidden, with the reason beside it.
- [ ] The same protection as on the app's own site: strict browser rules, limits for guessing and floods, sessions that can be ended, sealed messages between the site and the app that cannot be sent twice, uploads that can never run, and a check of its own files for changes.

Programs that a website of your own needs. Asked for on December 28, 2026.

- [x] The app downloads, installs and updates them (`core/hosting/backends.py`, `core/websites/`), always the newest version straight from their makers: PHP, a web server (Caddy, which also gets certificates by itself), MariaDB, and Cloudflare's tunnel. Nothing is bundled.
- [x] Each download is checked with the checksum or signature its maker publishes, and looked at by the virus scanner.
- [x] Their settings are safe from the start: PHP without its dangerous functions, a database that only this computer reaches, and no folder where an upload could run.
- [ ] They show up on the Updates page like every other add-on: a new version is tried first, and the old one comes back when it fails.

Accounts, for 3.3.0. Asked for on December 28, 2026.

- [ ] A real database under accounts, sign-ins, events and players: SQLite, which comes with Python and needs no setup. What is there now moves over by itself, with a copy kept.
- [ ] MariaDB, MySQL or PostgreSQL instead, for people who have one, with a button that tries the connection and one that moves everything there or back.
- [x] Names for the ready-made roles that say what they are for: Founder, Manager, Helper, Watcher, and Member for somebody who pays for a server. They can be renamed.
- [x] Ranks: nobody can change somebody of the same rank or above, or give away a right they do not have. One founder always stays.
- [x] Rights for one server only (a role for each server), access that ends on a date, and a list of who changed whose rights (the event log says who did it).

- [ ] More of your own: what the dashboard of the control panel shows, and the wording of every message.
- [x] Plug-ins that add pages to the site, with a guide and an example.
- [x] Mods from the site: pak files, and Lua mods for UE4SS.
- [x] Install UE4SS, PalSchema and PalDefender themselves from the site (Mods, Loaders; `core/site/answers/modfind.py`).

- [x] A mod browser inside the app: search, pictures, what each mod needs, and whether it works on a server. Nexus Mods within its rules for apps, and Thunderstore, which allows direct downloads. Every source is off until you turn it on.
- [x] The same mod browser on the control panel (Mods, Find), with a full page for each mod: one button installs it with the loader it needs, steps for doing it by hand, and Uninstall. Pictures come through the app, because a visitor's browser only talks to the site itself. Files of Nexus Mods are downloaded in the browser; the app finds them in the downloads folder, or they are chosen on the page.
- [x] New versions of mods are found, installed when nobody plays if that is wanted, and can be undone.
- [ ] Sign in with Nexus Mods in the browser. Premium accounts then download inside the app. Free accounts press "Mod Manager Download" on the mod's page, and the link comes back to the app. Needs a registration email from xKillerMaverick to Nexus Mods, which is ready in nexus.md. Until then everybody downloads with the browser and the app takes the file from there.
- [x] A download manager: one list of every transfer (mods, updates, add-ons, worlds, files to and from a distant server), with progress, speed, pause, carry on after a lost connection, try again, cancel, a limit on speed and on how many run at once, and a history. Checksums are checked. Uploads join the same list with the control panel.
- [x] Put a downloaded mod in properly: see what kind it is, say what it still needs, put it in the right folder, keep what it replaces, and be able to undo it.

## 8b. The site as your own website

Asked for on December 27, 2026. No half measures.

- [x] A choice when the app starts for the first time, and later in Remote control: this app's own site (chosen already), xkillerclan.com, or both.
- [x] The own site is on from the start, but only for this computer. It opens to the network or the internet when somebody made an account with a strong password.
- [x] Theme engine: colors, fonts, corner shape, spacing, shadows, borders, background picture, video or landscape, light and dark, movement on or off. Changes show at once in a preview. Save a theme, share it as one file, and go back.
- [x] Own logo, name, picture for the browser tab, words, menu order, links and footer.
- [x] Page maker: add, copy, remove and order pages, drag elements to another place, change their width, and set each one apart for phone and computer. Undo, a draft that only the maker sees, and earlier versions.
- [x] Elements: text, picture, video, button, columns, cards, questions and answers, countdown, news, rules, staff, gallery, download, link to Discord, frame for another page.
- [x] Palworld elements that show the real server: state and join address, players online, live map, best players and guilds, world settings in plain words, day and time in the world, mods needed to play, next restart, backups, season.
- [x] Who sees a page or an element: everybody, people who signed in, or some roles.
- [x] Ready-made sites to start from: clan, community, role play, player against player, school, hosting company.
- [x] A loading screen with several looks, the own logo in it, and a switch. It never holds the page back longer than the page needs.
- [x] Own CSS for people who know it. Own scripts stay in the closed frame that plug-ins use, so a design cannot steal a sign-in.
- [x] Look at the theme engine and the loading screen of xKillerMaverick's own website and use what fits, once he sends it.

## 9. Updates and safety nets

- [x] Python packages the app uses are updated from inside the app, tested first, and put back when something breaks.
- [x] Say when a newer Python is out, and help to install it.
- [x] The finished program brings its own Python, and uses a newer one of the computer once the whole app worked with it in a test (`core/otherpython.py`). Tried for real on Linux with 3.14 inside and 3.15 outside: used, and back again when its library was broken. Not yet on a real Windows or Mac.
- [x] Add-ons (UE4SS, PalDefender, save tools) are updated too, with the old version kept. When the server does not start with the new one, the old one returns by itself.
- [x] A Palworld update that changes something never stops the app. Each part fails alone, says so, and the rest goes on.

## 10. How the app runs

- [x] Start with the computer, run as administrator, or run as a service: Windows service, systemd on Linux, launchd on a Mac, each with only the rights it needs.
- [x] The game server never gets administrator rights it does not need.
- [x] Linux permissions, checked and put right from the app: who owns the server's files, whether the server and SteamCMD may run, whether passwords, keys and saves are private, folders everybody may write to, a server that runs as root, and a shared group for people who look after it together. Every change is shown first and can be undone.
- [x] The same for a Mac, where the app looks after a server on another computer: private settings and keys, `Launcher.command` allowed to run and not held back by macOS, opening at sign-in, and permission to reach the local network.

- [x] The same three places on every system to open the app from, with its own logo: the Start menu, app menu or Applications folder, the desktop, and pinned to the taskbar or Dock.
- [x] Each system's own interfaces for speed: hidden windows do not slow the server or the app down (Windows, macOS), heavy work runs on the cores that use little power, copies of files are made at once where the disk can do that, and the computer stays awake while it looks after a server.
- [x] Docker and Podman: run the server in a container on Windows, Linux and a Mac, and look after one that already runs.
- [x] Wine and Proton: run the Windows server on Linux or a Mac, for UE4SS and other mods that only exist for Windows.
- [x] Sandbox: keep the server away from everything it does not need, with what each system has for that.
- [x] SteamCMD everywhere: the one this app sets up, one that is already installed, and the one inside a container.
- [x] AMP by CubeCoders: notice a server that AMP looks after, and start, stop, update and read it through AMP, so that the two never fight over it. Taking a server over from AMP, with its world and settings, is also possible. The same for Pelican, Pterodactyl, LinuxGSM, systemd, Windows services and other containers.

Everywhere, for 3.3.0. Asked for on December 28, 2026.

- [x] A rented server without a screen: one line sets everything up, and the first account is made in the terminal or with a code in the browser.
- [x] An image of this app for Docker and Podman, with a ready Compose file. For Intel and AMD only, because Palworld has no server for ARM. Tried at GitHub with the real server: install, start, stop, start again.
- [x] An egg for Pelican and Pterodactyl (`packaging/panels/pterodactyl.json`) and a template for AMP (`packaging/panels/amp`), so that a hosting company can offer this app beside the server. The egg is tried at GitHub the way Wings runs it ([container.md](container.md)), the template was never in a real AMP.
- [x] Settings from the environment (address, port, folder), which is how hosting companies set things.
- [x] Behind another web server: a path of its own such as /palworld (`core/site/below.py`, [container.md](container.md)), and the right address of each visitor. Tried with a real nginx in front and every page opened behind it.
- [x] Hosts where nothing may be installed and only one folder is writable: the egg runs that way, with another user and a disk that cannot be written. Tried at GitHub with the real server from Steam.

- [ ] Intel Macs: Homebrew has nothing ready for them since September 2026, so a new Python by that way is built on the computer and takes long (`core/pieces.py`). Python's own package would be faster.
- [ ] Try all of that on the real thing: AMP, Pelican, a Windows service, Docker Desktop on Windows, and a Mac. So far AMP and the panels were only stand-ins.

## 11. Looks

- [x] New look with landscapes, own artwork, accent colors, light and dark.
- [x] Notices mouse, touch or keyboard and changes size by itself.
- [x] Theme files: five themes, and one small file for own colors, for the app and the control panel. Words stay readable whatever a file asks for. [themes.md](themes.md) says how.
- [ ] Check every page and pop-up in light mode, with touch sizes and in a small window.
- [x] The logo in the window and on the taskbar: the saved one from the website, else the clan's blue and red one, which the app draws itself, and never an empty picture.
- [x] New pictures for the README.

### The new look, 3.3.0

- [x] Sidebar, bar at the top, landscapes in layers that move with the mouse, smoother charts.
- [x] Dashboard of cards: move, hide and add them.
- [x] An engine for looks: colors, clear and frosted parts, shapes, order of the pages, and one file for all of it.
- [x] A check for look files, pictures and videos from outside. Nothing in them can run.
- [x] Appearance page for all of that, with save, open, undo and reset, and a list of what is in a file before it is used.
- [x] Own pictures and videos as a moving background.
- [x] Busy hours on the Players page, with the best hour for a restart.
- [x] The same looks on the control panel and the website, each with a layout for phone, tablet and wide screen.
- [ ] Every page once in light and dark, small, with fingers, and in German, Japanese and Russian.
- [x] Every text in 16 languages, and new pictures in the README.

### The clan's own site

- [ ] A design for xkillerclan.com from the templates xKillerMaverick bought. Their [license](https://themeforest.net/licenses/terms/regular/2.1) covers one site, so nothing of them comes into this repository. Here they are only ideas.

## 12. The community's tools

- [ ] A report on each tool: what it does, the Palworld version it was built for, whether it is alive, who took it over, and what this app uses from it. Old and abandoned tools are included for their ideas.
- [ ] Include xKillerMaverick's own archived PalworldSaveUtilities.
- [ ] Go through the list once more for good ideas that are still missing here.
- [x] Check every license, and thank everyone whose work or ideas are used: [THIRD-PARTY.md](../THIRD-PARTY.md). Andrew1175's credit and his beer link stay.
- [x] Put the license of Python, Qt and every package inside the finished downloads.

## 12b. Languages

- [x] The app and the control panel in the 17 languages of Palworld, with times, dates and numbers the way each one writes them.
- [x] Everybody on the control panel chooses for themselves, and anybody can put a word right without an update touching it.
- [x] A language of its own for the messages that go to Discord, Telegram, phones and into the game, because the players there may speak another one (`Engine.told`). What somebody wrote stays as it is, and so does the JSON for own programs.
- [ ] Languages that Palworld itself does not have, such as Ukrainian, Dutch and Czech.
- [ ] A native speaker reads each translation.

## 13. License

- [x] PolyForm Noncommercial: free for everyone who plays for fun, and a business needs a commercial license. [COMMERCIAL-USE.md](../COMMERCIAL-USE.md) says what counts.
- [x] Signs of a business bring up a reminder: after 30 days, 20, 10, then every day, in the window, on the control panel, in the game and on the website. A license ends it. In 3.2.0.
- [x] "Not a business" reports a false alarm to xKillerMaverick and stops the reminders until he decides.
- [x] Every install activates itself and says so. It has an ID, a ticket that proves it, and a mark of the computer that stays after installing again (`core/identity.py`). It asks the website at each start if it may go on. One that ignored five daily reminders is reported, and he can block it, or its IP address. A running server is never stopped.
- [x] A switch on the website turns activation on or off for every install at once. While it is off, no ID is sent.
- [x] Switches on xkillerclan.com decide which parts are free, one list for everybody. The app looks at each start, once a day, with "Check activation" on About, and with every check for updates. In 3.2.0.
- [x] The website signs its answers and the app ignores the rest, so nobody can put a false website in between. Updates are signed with another key that is not on the website.
- [x] The app compares its own files with the original at each start and once a day, and asks GitHub if the list is right. It offers to replace only the changed files or the whole app, and keeps the changed ones (`core/ownfiles.py`, `core/repair.py`).
- [ ] The same repair when the app cannot open any more: from the launcher and from the installer.
- [x] A copy with changed code can be blocked by the website while activation is on. Its page offers the repair and a request to be unblocked, and says when the answer was no.
- [x] Everybody hears when a feature is disabled, works again, becomes free or moves to the commercial license, with the reason. Its place in the app and in the control panel says so too.
- [x] Messages to everybody with a picture, and good wishes on holidays (`core/greetings.py`).
- [x] A website that looks hacked is left alone for 48 hours: links, questions for passwords, commands, infected pictures, wrong signatures, false updates (`core/doubt.py`, `assets/doubt.json`).
- [x] A user agreement: in the Windows installer, and in the app before anything else opens. Without a yes the app cannot be used and offers to uninstall itself. A privacy page beside it.
- [ ] Before activation is turned on: a lawyer reads the agreement, xKillerMaverick decides whose law counts and which name stands in it, and the website gets a private way to write about data.
- [ ] A message to one person or one install only, as an answer to a request.
- [ ] The website's side of that: the switches, the signature, the address the app asks, and a page for the administrator. [What it needs](website-activation.md).
- [ ] More that only a business needs: invoices, more than one shop.
- [x] A product key is a commercial license. Customers and the shop are locked without one, everything else is free. Keys are signed and work without the internet. [How to make them](product-keys.md). In 3.2.0.
- [ ] The website makes the keys after a payment and sends them by email. It needs a page of its own and a list of who has which key.

## 14. Release

- [x] The finished program for Windows, Linux and Mac (Intel, AMD and ARM), as an installer and as a portable version that keeps its settings beside itself, so it can live on a USB stick. Nothing in it is packed or hidden, so antivirus programs have no reason to complain.
- [x] The finished program updates itself and its packages, tries them out first, and goes back when they do not work.
- [x] Every family of Linux: `.deb`, `.rpm`, `.pkg.tar.zst` and an AppImage for the rest. Each one is installed, opened and removed on 16 systems at GitHub before a release. In 3.1.0.
- [ ] Linux app stores: Flathub, and the AUR for Arch. Both need an account of xKillerMaverick.
- [ ] A package source for each family, so that the system updates the app along with everything else.
- [ ] Sign the Linux packages. Needs a key that belongs to xKillerMaverick.
- [ ] A paid certificate for the Windows and Mac files, so that neither system asks when the app is opened for the first time. Needs xKillerMaverick.
- [x] Automatic checks green on Windows, Linux and macOS, with version 3.1.0.
- [x] Write down the lowest supported systems: they are in the README. Windows 7 cannot run this version of the app.
- [x] Changelog, README and pending.md up to date.
- [x] Publish release 2.0.0 for Windows and Linux.
- [x] Mac files on the release page, for Intel since 2.3.0 and for M chips since 2.4.0. Version 2.7.0 lacks the Intel files and 2.9.0 the ones for M chips; 3.0.0 has both.

## 15. At the very end

- [ ] A final pass over everything with another model, which reads the code with fresh eyes.
- [ ] An attack test of the control panel with [Decepticon](https://github.com/BitterSecurity/Decepticon) or [Strix](https://github.com/usestrix/strix), on a test copy with a throwaway world. Never against the live server, and against rented web space only after the company agreed.

## Not for this release

- A version for 32-bit Windows without a window of its own, used in the browser to look after a server on another computer. The library for the window (Qt) and the Palworld server itself only exist for 64-bit.
- A new version in C#. This is meant to be the last one in Python.
