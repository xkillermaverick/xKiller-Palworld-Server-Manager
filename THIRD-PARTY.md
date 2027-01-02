# The work of others

What this app is built with, what it can fetch for you, and who it learned from. Every license here was checked in December 2026.

Our own [license](LICENSE) covers our own code only. Everything below stays under the license its makers chose, and no rule of ours limits what theirs allow.

Is your work here and something is wrong or missing? [Write to us](https://github.com/xkillermaverick/xKillerOutpost/issues) and it will be put right.

## Where it started

[Palworld Dedicated Server Manager](https://github.com/Andrew1175/Palworld-Dedicated-Server-Manager) by Andrew Rutherford (Andrew1175) has no license, so its code belongs to him alone. This project began as a fork, which is why his versions are still in the history here. Version 2 was written from the beginning and contains none of his code. If the app helped you, [buy Andrew a beer](https://www.buymeacoffee.com/thewisestguy).

## Part of the app

| What | License | Business |
|---|---|---|
| [Python](https://docs.python.org/3/license.html) | PSF-2.0 | Yes |
| [Qt and PySide6](https://www.qt.io/qt-for-python) | LGPL-3.0 | Yes |
| [psutil](https://github.com/giampaolo/psutil) | BSD-3-Clause | Yes |
| [discord.py](https://github.com/Rapptz/discord.py) | MIT | Yes |
| [keyring](https://github.com/jaraco/keyring) | MIT | Yes |
| [aiohttp](https://github.com/aio-libs/aiohttp) | Apache-2.0 and MIT | Yes |
| [cryptography](https://github.com/pyca/cryptography) | Apache-2.0 or BSD-3-Clause | Yes |
| [Segno](https://github.com/heuer/segno) by Lars Heuer, for QR codes | BSD-3-Clause | Yes |
| [Inter](https://github.com/rsms/inter) typeface | [OFL-1.1](src/xkpal/assets/fonts/OFL.txt) | Yes |
| [Lucide](https://github.com/lucide-icons/lucide) icons, some of them from Feather | [ISC and MIT](src/xkpal/assets/icons/LICENSE) | Yes |
| The save editor's list of Pals, skills and items, from [PalworldSaveTools](https://github.com/deafdudecomputers/PalworldSaveTools) by Pylar | [MIT](src/xkpal/assets/game-license.txt) | Yes |
| What is known about the servers of other games: names, ports, settings and files, made from the [templates for AMP](https://github.com/CubeCoders/AMPTemplates) by CubeCoders and the AMP community | [MIT](src/xkpal/assets/games-license.txt) | Yes |
| The numbers for breeding, made from [PalCalc](https://github.com/tylercamp/palcalc) by Tyler Camp | MIT, in [the file itself](src/xkpal/assets/breeding.json) | Yes |

These bring smaller packages along, all under MIT, BSD, Apache-2.0 or PSF licenses. The license of each one is in its own folder next to it. The downloads that need no Python of your own have all of them together, in the folder `licenses`.

The Python in the downloads for Linux and Mac was built by [python-build-standalone](https://github.com/astral-sh/python-build-standalone) (MPL-2.0). The AppImage starts with the [AppImage runtime](https://github.com/AppImage/type2-runtime) (MIT, with parts of squashfuse, libfuse, zstd and musl). The portable version for Linux and the AppImage also bring small libraries from [Ubuntu](https://packages.ubuntu.com), unchanged, for systems without them: XCB, xkbcommon, Brotli, Zstandard and Kerberos, and on ARM libSM, libICE and libuuid. Their licenses are in the folder `licenses`. The Windows installer is made with [Inno Setup](https://jrsoftware.org/isinfo.php) by Jordan Russell and Martijn Laan, under [its own free license](https://jrsoftware.org/files/is/license.txt).

The player for video backgrounds is fetched from [pypi.org](https://pypi.org/project/PySide6-Addons/) when you first choose a video. It is Qt Multimedia (LGPL-3.0) with [FFmpeg](https://ffmpeg.org/legal.html) (LGPL-2.1 or later), both unchanged and in separate files.

Qt is used unchanged and stays in separate files, so you can replace it with your own build. Its source is at [download.qt.io](https://download.qt.io/official_releases/QtForPython/).

## Fetched only when you ask

These are separate programs. They come from their own makers, are not part of our download, and are not changed.

| What | License | Business |
|---|---|---|
| Palworld's dedicated server | [Pocketpair's agreement](https://eula.pocketpair.jp/eula-pdf/common/eula_20250318_en.pdf) | Ask Pocketpair first |
| Servers of other games, from Steam or from their makers | Each has its own. Minecraft asks for [its rules](https://aka.ms/MinecraftEULA) before the first start | Ask the maker of the game first |
| [Eclipse Temurin](https://adoptium.net), the Java that some of them need | GPL-2.0 with the Classpath Exception | Yes |
| [.NET](https://github.com/dotnet/core/blob/main/license-information.md) by Microsoft, which some of them need | MIT | Yes |
| [Paper](https://github.com/PaperMC/Paper) and [Fabric](https://fabricmc.net), servers for Minecraft | GPL-3.0 with MIT parts, and Apache-2.0 | Yes |
| [7-Zip](https://www.7-zip.org/) 26.00 by Igor Pavlov, to open installers of game servers. On Windows its 9.20 opens it first | [LGPL-2.1 or later, with parts under BSD](https://www.7-zip.org/license.txt) | Yes |
| SteamCMD by Valve | [Steam Subscriber Agreement](https://store.steampowered.com/subscriber_agreement/) | Ask Valve first |
| [PalDefender](https://github.com/Zvendson/PalDefender) by Zvendson | MIT | Yes |
| [UE4SS for Palworld](https://github.com/Okaetsu/RE-UE4SS) by Okaetsu | MIT | Yes |
| [PalSchema](https://github.com/Okaetsu/PalSchema) by Okaetsu | MIT | Yes |
| [PalworldSaveTools](https://github.com/deafdudecomputers/PalworldSaveTools) by Pylar and contributors | MIT, with GPL-3.0 parts | Yes |
| [Container image](https://github.com/thijsvanloef/palworld-server-docker) by thijsvanloef | MIT | Yes |
| [ClamAV](https://github.com/Cisco-Talos/clamav) by Cisco Talos | GPL-2.0 | Yes |
| [Caddy](https://github.com/caddyserver/caddy) | Apache-2.0 | Yes |
| [nginx](https://nginx.org/LICENSE) | BSD-2-Clause | Yes |
| [Apache HTTP Server](https://httpd.apache.org), for Windows from [Apache Lounge](https://www.apachelounge.com) | Apache-2.0 | Yes |
| [cloudflared](https://github.com/cloudflare/cloudflared) by Cloudflare | Apache-2.0, and [Cloudflare's terms](https://www.cloudflare.com/website-terms/) for the service | Yes |
| [PHP](https://github.com/php/php-src/blob/master/LICENSE), for Linux and Mac built by [StaticPHP](https://static-php.dev) | PHP-3.01 or BSD-3-Clause, by version | Yes |
| [MariaDB](https://github.com/MariaDB/server) | GPL-2.0 | Yes |
| [WordPress](https://wordpress.org/about/license/) | GPL-2.0 or later | Yes |

## Services it can ask

All of them are off until you turn them on.

| What | Good to know |
|---|---|
| [VirusTotal](https://docs.virustotal.com/reference/public-vs-premium-api) | A free key is for private use only. A business needs a premium key. |
| [Discord](https://discord.com/developers/docs/policies-and-agreements/developer-terms-of-service), email, [ntfy](https://ntfy.sh) | You use your own bot, account or topic, under their terms. |
| [Nexus Mods](https://help.nexusmods.com/article/114-api-acceptable-use-policy) | Mods are listed here and downloaded on their website, with your own account. Each mod has its own author and terms. |
| [Modrinth](https://docs.modrinth.com/api/) | Mods for Minecraft. Open to everybody. Each mod has its own author and license. |
| [Thunderstore](https://thunderstore.io/api/docs/) | Open to everybody. Each mod has its own author and license. |
| [SteamCMD API](https://github.com/steamcmd/api) | Run by volunteers. It is only asked for the newest version of the server. |

## Thank you

These projects showed what server owners need. Their ideas helped, and none of their code is used here.

- [palworld-server-docker](https://github.com/thijsvanloef/palworld-server-docker) by thijsvanloef, MIT. Most of the numbers for older versions of the server come from [its guide](https://palworld-server-docker.loef.dev/guides/pinning-game-version).
- [palworld-server-tool](https://github.com/zaigie/palworld-server-tool) by zaigie, Apache-2.0
- [PalServerTools](https://github.com/HaitaoJin/PalServerTools) by HaitaoJin, Apache-2.0
- [PalworldServerManager](https://github.com/tianyu-00/PalworldServerManager) by tianyu-00, MIT
- [palworld-ds-gui](https://github.com/diogomartino/palworld-ds-gui) by diogomartino, MIT
- [Dedicated Server Auto Start Stop](https://github.com/nomomo/PalWorld-Dedicated-Server-Auto-Start-Stop) by nomomo, MIT
- [PalworldServerLauncher](https://github.com/SSyl/PalworldServerLauncher) by SSyl, GPL-3.0
- [PalworldServerTools](https://github.com/shupershuff/PalworldServerTools) by shupershuff, GPL-3.0
- [palworld-server-manager](https://github.com/PrakashMandal-IV/palworld-server-manager) by PrakashMandal-IV, GPL-3.0
- [palworld-server-dashboard](https://github.com/RNZ01/palworld-server-dashboard) by RNZ01, MIT
- [AutoPalExpress](https://github.com/Kvitekvist/AutoPalExpress) by Kvitekvist, MIT
- [MystTiq Palworld Server Manager](https://github.com/Wad3M/MystTiq-Palworld-Server-Manager) by Wad3M, MIT
- [palworld-admin](https://github.com/Lukium/palworld-admin) by Lukium, no license
- [palworld-server-manager](https://github.com/TRRabbit/palworld-server-manager) by TRRabbit, no license
- [palworld-coord](https://github.com/palworldlol/palworld-coord) by palworldlol, MIT
- [palcenter](https://github.com/shanebionic/palcenter) by shanebionic, MIT
- [kraken-decode](https://github.com/MaddisonM79/kraken-decode) by Maddison M, MIT. Its description of the format is what our unpacker for saves was written from.
- [CityHash](https://github.com/google/cityhash) by Google, MIT. Palworld makes player IDs with it, and we follow its steps.
- [palworld-coop-migrator](https://github.com/haggyroth/palworld-coop-migrator) by haggyroth, MIT
- [palworld-oodle-hostfix](https://github.com/CraftHell/palworld-oodle-hostfix) by CraftHell and contributors, MIT
- [palworld-hostfix-toolkit](https://github.com/quadrantbs/palworld-hostfix-toolkit) by quadrantbs, MIT
- [palworld-save-relay](https://github.com/Aues6uen11Z/palworld-save-relay) by Aues6uen11Z and contributors, MIT
- [Co-op to Dedicated Server Migration Tool](https://github.com/NFZ-441/Palworld-Co-op-to-Dedicated-Server-Migration-Tool) by NFZ-441, MIT
- [palworld-save-tools](https://github.com/cheahjs/palworld-save-tools) by Jun Siang Cheah, MIT. The small worlds in our tests come from there. They are not part of the app.
- [palworld-save-repair](https://github.com/YDKK/palworld-save-repair) by YDKK, MIT
- [XGP-save-extractor](https://github.com/Z1ni/XGP-save-extractor) by Mark Mäkinen, MIT
- [palworld-xgp-import](https://github.com/HarukaMa/palworld-xgp-import) by HarukaMa, public domain
- [palworld-save-sync](https://github.com/Danielsvox/palworld-save-sync) by Danielsvox, public domain
- [Pal Studio](https://github.com/oMaN-Rod/palstudio) by oMaN-Rod, GPL-3.0. It showed what a good save editor can do.
- [PalEdit](https://github.com/EternalWraith/PalEdit) by EternalWraith and contributors, MIT
- [PalworldSaveEditor](https://github.com/iebb/PalworldSaveEditor) by iebb, MIT
- [Palworld Pal Editor](https://github.com/KrisCris/Palworld-Pal-Editor) by KrisCris, GPL-3.0
- [Palworld Save Studio](https://github.com/RayChen200318/palworld-save-studio) by RayChen200318, GPL-3.0
- [palworld-server-toolkit](https://github.com/magicbear/palworld-server-toolkit) by magicbear, MIT
- [palworld-save-converter](https://github.com/dedimoa-dev/palworld-save-converter) by dedimoa-dev, GPL-3.0
- [palworld-uid-swap](https://github.com/dowoge/palworld-uid-swap) by dowoge, GPL-3.0
- [Takaro](https://takaro.io/games/palworld), a paid service. Two of the numbers for older versions come from its connectors.
- [SteamDB](https://steamdb.info/depot/2394011/manifests/), which knows on which day each version of the server appeared
- [AMP](https://cubecoders.com/AMP) by CubeCoders, a paid product
- [Pterodactyl](https://github.com/pterodactyl/panel), MIT
- [Pelican](https://github.com/pelican/panel), AGPL-3.0
- [LinuxGSM](https://github.com/GameServerManagers/LinuxGSM) by Daniel Gibbs, MIT

The names of Pals, skills and items belong to Pocketpair, and so does everything else from the game. No picture of the game is used.

Palworld is a trademark of Pocketpair. This app is not affiliated with Pocketpair, Valve or anyone else named here, and none of them endorse it.
