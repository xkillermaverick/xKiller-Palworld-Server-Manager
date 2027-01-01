# xKiller Outpost

The manager for Palworld servers and those of more than 300 other games, called xKiller Palworld Server Manager until version 3.6. A free app that installs, runs, backs up and looks after a Palworld dedicated server. It is free for everyone who plays for fun, with any number of friends, and needs no account.

![The dashboard, showing players, server speed, memory and the plan for the day](docs/dashboard.webp)

## Get it

Take the file for your computer from [the newest release](https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager/releases/latest). Everything it needs is inside, also Python.

| | Installed | Portable, for a folder or a USB stick |
|---|---|---|
| Windows 10 (1809 or newer) and 11 | `windows-x64-setup.exe` | `windows-x64-portable.zip` |
| Windows 11 on ARM | `windows-arm64-setup.exe` | `windows-arm64-portable.zip` |
| Debian 12, Ubuntu 22.04, Mint, Pop!_OS and newer | `.deb` | `portable.tar.gz` or `.AppImage` |
| Fedora, Red Hat 9, Rocky, AlmaLinux, openSUSE and newer | `.rpm` | the same |
| Arch, Manjaro, EndeavourOS, CachyOS | `.pkg.tar.zst` | the same |
| Steam Deck, Bazzite, Void and other Linux | `.AppImage` | the same |
| macOS 14.4 or newer | `mac-arm64.dmg` (Apple processor) or `mac-intel.dmg` | `mac-arm64-portable.zip` or `mac-intel-portable.zip` |

- **Installed:** Windows asks if the app is for you or for everybody on the computer. Settings and backups are kept in your own user folder, and stay when you uninstall it.
- **Without anybody in front of it:** `...-setup.exe /VERYSILENT /ALLUSERS /AGREE=yes /TASKS=desktop /DEFAULTS="interface.theme=dark"`. `AGREE=yes` accepts the user agreement for everybody on that computer. `DEFAULTS` are the settings people start with, with a `;` between them, under the names they have in `settings.json`.
- **Portable:** settings and backups are kept in the folder `data` beside the app. Unpack it anywhere and open it.
- **Linux:** files for a normal computer have `linux-x64` in their name, files for ARM have `linux-arm64`. Double-click a package, or install it in a terminal:
  - Debian and Ubuntu: `sudo apt install ./xKiller*.deb`
  - Fedora and Red Hat: `sudo dnf install ./xKiller*.rpm`
  - openSUSE: `sudo zypper install --allow-unsigned-rpm ./xKiller*.rpm`
  - Arch: `sudo pacman -U ./xKiller*.pkg.tar.zst`
- **AppImage:** allow it to run (Properties, Permissions), then open it. Nothing is installed. For a portable one, put an empty file called `portable.txt` beside it.
- **Linux on ARM** needs glibc 2.39, so Ubuntu 24.04, Debian 13, Fedora 40 or newer. Alpine and NixOS need a container such as [Distrobox](https://distrobox.it).
- **Mac:** `.dmg`, or the portable version. Choose arm64 for a Mac with an M chip and intel for one with an Intel processor.
- **The first time you open it:** the files are not signed with a paid certificate, so Windows may say that it does not know the app. Choose More info, then Run anyway. On a Mac, open System Settings, Privacy & Security, and choose Open Anyway. `SHA256SUMS.txt` on the release page lets you check that a file arrived as it was built.
- **Updates:** the app updates itself and its parts from inside. A new version is tried out first, and the one you installed is always there to come back to.
- **Nobody changes it unnoticed:** at each start the program compares its own code with the original, and puts the original back when something was changed. Updates have to be signed by us. [Your own version](SHARE-BACK.md) is welcome: run the source, or build it.

## Or run the source

You need [Python](https://www.python.org/downloads/) 3.13 or newer. The newest version is best.

1. On this page, choose Code, then Download ZIP, and unpack it.
2. Open the file for your system:
   - Windows: `Launcher.cmd`
   - Linux: `Launcher.sh`
   - Mac: `Launcher.command`. If macOS blocks it, open System Settings, Privacy & Security, and choose Open Anyway.
3. The first start downloads the app's parts, which takes a minute or two.
4. Choose a server you already have, or let the app install a new one from Steam.

Everything the launcher downloads goes in a folder called `.venv` next to it. Settings and backups are kept in your own user folder.

On Debian and Ubuntu, run `sudo apt install python3-venv libxcb-cursor0 libegl1` first. Valve's SteamCMD is a 32-bit program. When Linux cannot start it, the app offers to add what is missing. Red Hat 10 and its relatives have no 32-bit programs any more, so choose "In a container" under Settings, Server there.

## What works where

| | Windows | Linux | Mac |
|---|---|---|---|
| Install and run a server | Yes | Yes | [Palworld has no Mac server](https://docs.palworldgame.com/getting-started/requirements/). In a container, not tried on a real Mac yet |
| Run it in Docker or Podman | Yes, not tried on a real PC yet | Yes | Not tried on a real Mac yet |
| Run it in a sandbox | Yes | Yes, with Bubblewrap | No |
| Run the Windows server with Wine or Proton | Not needed | Yes | Not tried on a real Mac yet |
| Look after a server on another computer | Yes | Yes | Yes |
| PalDefender | Yes | Yes, [on ordinary 64-bit computers](https://github.com/Zvendson/PalDefender/blob/main/docs/en/Installation.md) | No |
| Look after the server without a window, as a service | Yes | Yes, with systemd | Not tried on a real Mac yet |
| Mods, UE4SS, PalworldSaveTools | Yes | With Wine, not tried with real mods yet | No |

[Pocketpair supports server mods on Windows only](https://docs.palworldgame.com/settings-and-operation/mod).

For a server on another computer you can see players and the map, send messages, save, stop, kick and ban. Use this at home or over a VPN. Pocketpair says [this connection should not be opened to the internet](https://docs.palworldgame.com/api/rest-api/palwold-rest-api/).

## What it does

- **Other games:** Minecraft, Rust, Valheim, ARK, Terraria and more than 300 others, each with its settings, console, players, mods from the Workshop, backups and restarts. New ones are installed with one click, and a server you already have is taken over as it is.
- **Setup:** installs, updates and repairs the server with Valve's SteamCMD.
- **How it runs:** by itself, in a container, with Wine or in a sandbox. If AMP, Pelican, Pterodactyl, LinuxGSM, systemd or a Windows service already runs your server, the app asks that program instead of working against it.
- **Without a window:** a service that starts with the computer and does everything the app does, also when nobody is signed in. Opening the app takes over, closing it hands the work back. In a terminal, use `--no-window`, or `--at-boot on`. [Rented computers and containers](docs/container.md) get their first account from a link.
- **World tools:** bring a co-op world to the server, take the server's world into a co-op game, move worlds between Steam and the Xbox app, and give a character to another account. Repair a damaged world, clean out what does not belong in a save, or go back to an older copy. A check at every start is there too, if you turn it on. Every job works on a copy.
- **Save editor:** change Pals, bags, chests, guilds and characters in the world of your server, or in any other world. Levels, talents, skills, work, items and more, for one Pal or a hundred at once. It allows what the game allows, points out what cannot be in an ordinary game, and makes a backup first. The server is only off for the short restart. Pals can be saved as a file and brought into another world.
- **Breeding:** which parents a Pal needs, what two Pals can have, and the shortest way to a Pal from the ones you or your friends have.
- **World settings:** all 123 settings of Palworld 1.1 with search, plain names and presets.
- **Players:** kick, ban, bans that end by themselves, an invited players list, history and a live map.
- **Backups:** on a timer and before restarts, beside the ones Palworld makes itself or instead of them. Each one is checked, and can go to a second disk, a WebDAV folder such as Nextcloud, or S3 storage.
- **Tune-up:** looks at your processor, memory and disk and recommends settings for the number of players you want, each with its reason. It also finds mistakes in the settings files.
- **Palworld versions:** keeps the version before each update, so you can go back to it with the world of that time, or stay on the one you have.
- **Test an update first:** the new Palworld starts on a hidden copy with your world and mods. You see if it runs, how fast, and which mod breaks it. When it fails, your server stays as it is.
- **Keeping it running:** restarts after a crash or freeze, scheduled restarts with a countdown, a memory limit, and updates when Palworld has one.
- **Crash detective:** after a crash it reads what Palworld and the computer wrote down, and says what happened and what helps. It also notices a server that hangs, and names the mod that causes it.
- **Protection:** one page shows everything that is protected: the control ports, the server's programs and mods, world settings, bans, the world, its backups, the control panel and the app's own files. You are told about guessed passwords, strangers, floods, and anything that was changed without you. It never turns the server off by itself.
- **Rules for players:** names, words, spam and impossible levels, each with the answer you choose.
- **Virus scanners:** Microsoft Defender, another antivirus of this computer, ClamAV or all of them look at mods and downloads.
- **Sleep when empty:** closes an empty server and wakes it when someone tries to join.
- **Timetable:** restart, start, stop, update, save, back up, send a message, use a preset, run a command or a program of your own, on chosen days or every few hours. An event such as double XP ends by itself.
- **Messages:** a welcome, repeating messages, and theme days that switch presets.
- **An address that stays:** a name such as play.example.com keeps leading to your server when your internet address changes, with 22 dynamic DNS services.
- **Your website:** a website for your players that you build by dragging, with a control panel for you and the people you invite.
- **Alerts:** Discord, Slack, Telegram, email, phone through ntfy or Pushover, or any web address.
- **Discord bot:** check and control the server from your own Discord.
- **Mods:** search Nexus Mods and Thunderstore, see what works on a server and what each mod needs, and add, update, turn off or undo mods. Each one goes in its right folder.
- **More than one server:** each has its own window, and the page Servers shows them all, also those on other computers. Start, stop, restart, update or back up several in one step, one after the other, and share their bans.
- **Renting out servers:** each customer sees only their own servers on the control panel, and paid orders from Stripe, WHMCS or your own shop set themselves up. Needs a [commercial license](COMMERCIAL-USE.md).
- **Your look:** light or dark, ten sets of colors, and eight landscapes that follow the time of day and what the server is doing, or your own picture or video. Change every color, corner and background, move or hide pages and cards, and [save it all as one file](docs/themes.md). The control panel can wear the same look. Words stay readable whatever the colors are.
- **Languages:** the app and the control panel speak all 17 languages of Palworld. A machine made the translations, and [you can put a word right](docs/languages.md) without waiting for an update.

Every part can be turned off. A part that is off uses no memory.

![The settings of a world, with groups, search and plain names](docs/world-settings.webp)

![Appearance, with the ready colors, in the light look](docs/appearance.webp)

![The page Players with the landscape Northern lights](docs/northern-lights.webp)

![The dashboard in Japanese, with the light look and the landscape Frozen peaks](docs/japanese.webp)

## Remote control

### Your website

The app has a website for your players: who is online, the live map, rules, news, and how to join. Build it by dragging elements onto the page, or start from one of seven ready-made designs. [How it works](docs/website.md).

![A website made with the design Clan](docs/website.webp)

![The page maker, with the list of elements beside the page](docs/page-maker.webp)

Behind it is a control panel for you. The people you invite sign in with a browser, also on a phone, and see only what you allow each of them. Pages that others made can be added as [plug-ins](docs/plug-ins.md).

It runs on your own computer, and only opens there at first. Let others in under **Remote control**, **Your website**. To reach it from outside, use Cloudflare Tunnel, Caddy or nginx, or open the port in your router.

![The first page of the control panel, with the server, its numbers, who plays and what comes next](docs/control-panel.webp)

### Customers

For those who rent out servers. Give each customer their servers, a player limit and a last day. They sign in to the same control panel, see only what is theirs, and can invite their own people. [Connect a shop](docs/shop.md), and paid orders do all of this by themselves.

![The page Customers, with who rents which server and until when](docs/customers.webp)

This has been tried with stand-ins, not yet with a real shop.

### Several computers

Two copies of this app can be linked, so that one of them looks after the servers of both. On the computer with the server, open **Remote control**, **Your website** and turn on **Other managers** under People. It makes a code that works once. Paste it on the page **Servers** of the other computer. You choose what the other manager may do, and either side can end the link at any time. The connection is direct and encrypted, and nothing goes through a website.

### The xKiller Clan website

The app works fully without an account. There are two ways to connect it with the xKiller Clan website, and one is enough:

- **Sign in.** Your browser opens the website, you say yes there, and the app goes on by itself. It never sees your password.
- **Pair code.** The app shows a short code, and you type it at xkillerclan.com/pair on your phone or another computer.

Whoever is signed in can start, stop, restart, save, update and back up the server from the website, and send its players a message, but only after you allowed it in the app. You can turn it off at any time. The website is not online yet, so none of this can be used today.

A sign-in for good is only asked about when the app checks for updates. One with a limit needs the website once every 30 days, and the app says so a week before. **Offline mode** on the Remote control page keeps the app from contacting the website at all.

## Privacy

- Worlds, backups, passwords, chat and who your players are stay on your computer. Passwords and keys are encrypted or kept in the system's own password store.
- xkillerclan.com only hears a question for switches and messages, which says nothing about you. It hears more only when activation is on there, or when you connect the app with an account.
- Offline mode keeps the app away from it completely.

[The privacy page](src/xkpal/assets/privacy.md) says it in full.

## Problems

Under Settings, App, choose Save report. It leaves out passwords, addresses and player IDs. Then [open an issue](https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager/issues).

[What changed](src/xkpal/assets/changelog.txt) and [what is still to do](docs/todo.md) are listed separately. To change the code by hand, start with the [code guide](docs/code-guide.md).

## Credits

**Andrew Rutherford ([Andrew1175](https://github.com/Andrew1175))** made the original [Palworld Dedicated Server Manager](https://github.com/Andrew1175/Palworld-Dedicated-Server-Manager). This project began as a fork of it and exists because of his work. If it helped you, [buy Andrew a beer](https://www.buymeacoffee.com/thewisestguy). His thanks to his supporters daisame.bsky.social and CBesty stay here too.

Version 2 is made by [xKiller Clan](https://www.buymeacoffee.com/xkillermaverick). It was written from the beginning and contains none of the original code.

Thank you to everyone whose projects showed what server owners need: thijsvanloef, zaigie, HaitaoJin, tianyu-00, diogomartino, nomomo, SSyl, shupershuff, PrakashMandal-IV, RNZ01, Kvitekvist, Wad3M, Lukium, TRRabbit, palworldlol, shanebionic, Takaro, CubeCoders, Pterodactyl, Pelican and LinuxGSM. Their ideas helped, and none of their code is used here.

[The work of others](THIRD-PARTY.md) links to each of them, and lists every part, tool and service with its license.

## License

Free for everyone who runs a server for fun: friends, clans, public communities of any size, schools and charities. Donations and memberships that help pay for the server are fine. A business needs a commercial license: for renting out servers, running one for a company, or earning more than the server costs. That license is a product key. It unlocks Customers and the shop, the only two parts that are locked. [What counts as a business](COMMERCIAL-USE.md) says it in full.

You may change the app and share your version. Then [your changes come back](SHARE-BACK.md), so that everybody gets them.

The legal text is the [PolyForm Noncommercial License 1.0.0](LICENSE), and the app also asks you to accept its [user agreement](src/xkpal/assets/agreement.md). Copies of version 2 published here before that license was added, on December 27, 2026, were under the MIT License and stay under it.

Not affiliated with or endorsed by Pocketpair. Palworld is their trademark.
