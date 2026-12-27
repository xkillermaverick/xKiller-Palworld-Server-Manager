# xKiller Palworld Server Manager

A free app that installs, runs, backs up and looks after a Palworld dedicated server. It is free for everyone who plays for fun, with any number of friends, and needs no account.

![The dashboard, showing players, server speed, memory and the plan for the day](docs/dashboard.png)

## Start it

You need [Python](https://www.python.org/downloads/) 3.13 or newer. The newest version is best.

1. On this page, choose Code, then Download ZIP, and unpack it.
2. Open the file for your system:
   - Windows: `Launcher.cmd`
   - Linux: `Launcher.sh`
   - Mac: `Launcher.command`. If macOS blocks it, open System Settings, Privacy & Security, and choose Open Anyway.
3. The first start downloads the app's parts, which takes a minute or two.
4. Choose a server you already have, or let the app install a new one from Steam.

Everything the launcher downloads goes in a folder called `.venv` next to it. Settings and backups are kept in your own user folder.

On Debian and Ubuntu, run `sudo apt install python3-venv libxcb-cursor0 libegl1` first. A new server on Linux also needs `lib32gcc-s1` for Valve's SteamCMD.

## What works where

| | Windows | Linux | Mac |
|---|---|---|---|
| Install and run a server | Yes | Yes | [Palworld has no Mac server](https://docs.palworldgame.com/getting-started/requirements/). In a container, not tried on a real Mac yet |
| Run it in Docker or Podman | Yes, not tried on a real PC yet | Yes | Not tried on a real Mac yet |
| Run it in a sandbox | Yes | Yes, with Bubblewrap | No |
| Run the Windows server with Wine or Proton | Not needed | Yes | Not tried on a real Mac yet |
| Look after a server on another computer | Yes | Yes | Yes |
| PalDefender | Yes | Yes, [on ordinary 64-bit computers](https://github.com/Zvendson/PalDefender/blob/main/docs/en/Installation.md) | No |
| Mods, UE4SS, PalworldSaveTools | Yes | With Wine, not tried with real mods yet | No |

[Pocketpair supports server mods on Windows only](https://docs.palworldgame.com/settings-and-operation/mod).

For a server on another computer you can see players and the map, send messages, save, stop, kick and ban. Use this at home or over a VPN. Pocketpair says [this connection should not be opened to the internet](https://docs.palworldgame.com/api/rest-api/palwold-rest-api/).

## What it does

- **Setup:** installs, updates and repairs the server with Valve's SteamCMD.
- **How it runs:** by itself, in a container, with Wine or in a sandbox. If AMP, Pelican, Pterodactyl, LinuxGSM, systemd or a Windows service already runs your server, the app asks that program instead of working against it.
- **World settings:** all 123 settings of Palworld 1.1 with search, plain names and presets.
- **Players:** kick, ban, bans that end by themselves, an invited players list, history and a live map.
- **Backups:** on a timer and before restarts. Each one is checked, and can go to a second disk.
- **Keeping it running:** restarts after a crash or freeze, scheduled restarts with a countdown, a memory limit, and updates when Palworld has one.
- **Sleep when empty:** closes an empty server and wakes it when someone tries to join.
- **Messages:** a welcome, repeating messages, and theme days that switch presets.
- **Alerts:** Discord, email, phone through ntfy, or any web address.
- **Discord bot:** check and control the server from your own Discord.
- **More than one server:** each opens in its own window.

Every part can be turned off. A part that is off uses no memory.

![World settings, with groups, search and plain names](docs/world-settings.png)

## Remote control

The app works fully without an account. There are three ways to connect it with the xKiller Clan website, and one is enough:

- **Sign in.** Your browser opens the website, you say yes there, and the app goes on by itself. It never sees your password.
- **Pair code.** The app shows a short code, and you type it at xkillerclan.com/pair on your phone or another computer.
- **Product key.** For somebody without an account. It activates the app on one computer and gives nobody remote control.

Whoever is signed in can start, stop, restart, save, update and back up the server from the website, and send its players a message, but only after you allowed it in the app. You can turn it off at any time. The website is not online yet, so none of this can be used today.

A license for good is only asked about when the app checks for updates. One with a limit needs the website once every 30 days, and the app says so a week before. **Offline mode** on the Remote control page keeps the app from contacting the website at all.

## Privacy

- Passwords and keys are encrypted or kept in the system's own password store, never in the settings file.
- The app sends nothing anywhere unless you turn on a part that needs it.
- Nothing is sent to the website before you press a button for it, and nothing at all in offline mode.
- The website is never sent your admin password, players' addresses, folder names or settings file.

## Problems

Under App settings, choose Save a problem report. It leaves out passwords, addresses and player IDs. Then [open an issue](https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager/issues).

[What changed](src/xkpal/assets/changelog.txt) and [what is still to do](docs/todo.md) are listed separately. To change the code by hand, start with the [code guide](docs/code-guide.md).

## Credits

**Andrew Rutherford ([Andrew1175](https://github.com/Andrew1175))** made the original [Palworld Dedicated Server Manager](https://github.com/Andrew1175/Palworld-Dedicated-Server-Manager). This project began as a fork of it and exists because of his work. If it helped you, [buy Andrew a beer](https://www.buymeacoffee.com/thewisestguy). His thanks to his supporters daisame.bsky.social and CBesty stay here too.

Version 2 is made by [xKillerMaverick](https://www.buymeacoffee.com/xkillermaverick). It was written from the beginning and contains none of the original code.

Many community projects showed what server owners need. Their ideas helped, and none of their code is used here:

- [palworld-server-docker](https://github.com/thijsvanloef/palworld-server-docker) by thijsvanloef
- [palworld-server-tool](https://github.com/zaigie/palworld-server-tool) by zaigie
- [PalServerTools](https://github.com/HaitaoJin/PalServerTools) by HaitaoJin
- [PalworldServerManager](https://github.com/tianyu-00/PalworldServerManager) by tianyu-00
- [palworld-ds-gui](https://github.com/diogomartino/palworld-ds-gui) by diogomartino
- [Dedicated Server Auto Start Stop](https://github.com/nomomo/PalWorld-Dedicated-Server-Auto-Start-Stop) by nomomo
- [PalworldServerLauncher](https://github.com/SSyl/PalworldServerLauncher) by SSyl
- [PalworldServerTools](https://github.com/shupershuff/PalworldServerTools) by shupershuff
- [palworld-server-manager](https://github.com/PrakashMandal-IV/palworld-server-manager) by PrakashMandal-IV
- [palworld-server-dashboard](https://github.com/RNZ01/palworld-server-dashboard) by RNZ01
- [AutoPalExpress](https://github.com/Kvitekvist/AutoPalExpress) by Kvitekvist
- [MystTiq Palworld Server Manager](https://github.com/Wad3M/MystTiq-Palworld-Server-Manager) by Wad3M
- [palworld-admin](https://github.com/Lukium/palworld-admin) by Lukium
- [palworld-server-manager](https://github.com/TRRabbit/palworld-server-manager) by TRRabbit
- [palworld-coord](https://github.com/palworldlol/palworld-coord) by palworldlol
- [palcenter](https://github.com/shanebionic/palcenter) by shanebionic
- [Takaro](https://takaro.io/games/palworld)

The app can download [PalDefender](https://github.com/Zvendson/PalDefender), [UE4SS for Palworld](https://github.com/Okaetsu/RE-UE4SS) and [PalworldSaveTools](https://github.com/deafdudecomputers/PalworldSaveTools) from their own pages when you ask. They stay separate programs under their own licenses.

It is built with [Python](https://www.python.org/), [Qt for Python](https://doc.qt.io/qtforpython-6/), [psutil](https://github.com/giampaolo/psutil), [discord.py](https://github.com/Rapptz/discord.py), [keyring](https://github.com/jaraco/keyring), the [Inter](https://github.com/rsms/inter) typeface and [Lucide](https://github.com/lucide-icons/lucide) icons.

## License

Free for everyone who runs a server for fun: friends, clans, public communities of any size, schools and charities. Donations and memberships that help pay for the server are fine. Only a business needs a product key: renting out servers, running one for a company, or earning more than the server costs. [What counts as a business](COMMERCIAL-USE.md) says it in full.

The legal text is the [PolyForm Noncommercial License 1.0.0](LICENSE). Copies published before December 27, 2026 were under the MIT License and stay under it.

Not affiliated with or endorsed by Pocketpair. Palworld is their trademark.
