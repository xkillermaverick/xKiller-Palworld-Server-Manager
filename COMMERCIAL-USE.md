# What is free, and what needs a commercial license

The app is free for everyone who runs a server for fun. Only a business needs a commercial license, which is a product key.

Two parts of the app are made for a business and stay locked without one: **Customers**, for renting out servers, and the **shop** that belongs to it. Everything else works for everybody.

The size of your server never matters. Two friends or two thousand members, one server or ten, it stays free. Giving friends access to your servers is free too.

## Always free

- Playing with friends, family, a clan or a public community of any size.
- As many servers of your own as you like, on your own computer or on a rented one.
- Donations, shared costs and memberships that help pay for the server, also when you thank people with a rank or another extra.
- Streaming or making videos on your server, also when the videos earn money.
- Schools, charities, public bodies and other noncommercial organizations.
- Trying the app out, learning from its code, and changing it for yourself. When you share a changed version, [send the changes back](SHARE-BACK.md).

## Needs a commercial license

- Renting or selling servers to other people, or looking after their servers for money.
- Running a server as part of a business, for example at a paid event, for paying guests or to advertise something.
- Making a profit: keeping more from paid access, ranks, a shop or advertising than the server costs you.
- Selling this app, or making it part of something you sell.

Costs are what you pay for the server and the community around it: hosting, hardware, electricity, a website, plug-ins. Money that is left over and goes into next month's bills is not profit.

To get a license, or when you are not sure, [write on GitHub](https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager/discussions). Most things people ask about turn out to be free.

## What a product key does

It is your commercial license. It unlocks Customers, the shop, and your own logo and name in the app itself and on the loading screens, and it allows the uses listed above on the computer where it is entered, for as long as it is active. It is either a subscription with an end date, or perpetual.

Enter it under Settings, About. It works without the internet, counts for every server on that computer, and nothing about it is sent anywhere.

When a license ends, customers keep everything for 30 more days, and the app tells you in time. After that, their pages and the shop are paused, and the app and the loading screens show its own name and logo, until you enter a new key. Your logo and name on the control panel stay, because those are free. No server stops, and nothing is deleted.

The code of this app is open, so somebody could take the lock out. The license below does not allow using it for a business that way.

## How the app notices

From version 3.2.0 on, the app looks for these signs:

- Customers is on.
- The server's name, description or messages point to a paid shop, sell ranks, or offer servers for rent.
- The computer is managed by an organization.
- TCAdmin, a panel made for companies that rent out servers, is installed.

The number of players or servers, donations, a rented computer and AMP, Pelican or Pterodactyl are not signs.

When it finds one, a message says why, and that the app is not intended for commercial use without activation. It comes back after 30 days, then after 20, then after 10, and then every day. The first one is only for you. The later ones are also shown to your players and to visitors of your website.

### If you are not a business

Choose **Not a business** in the message. From then on you are not reminded.

While activation is on, xKiller Clan looks at the report. You see what is sent, and can add a line about your server. Only when we disagree do the messages come back.

### If you are a business

Enter a product key, and the messages end at once. While activation is on, whoever closes the daily message five days in a row is reported as a business without a license, and can be blocked.

### Blocking

While activation is on, xKiller Clan can block an install, a computer or an IP address on xkillerclan.com. Only we can, with one exception: we can switch on that copies with changed program code are blocked by themselves. A blocked app starts nothing new. A running server goes on, stopping and backing up still work, and nothing is deleted. From there you can ask to be unblocked, and a product key ends the block.

**A changed copy** can repair itself with one click: only the changed files, or the whole app, from GitHub. Then the block ends by itself. Other colors, pictures or words are no change. The finished program also looks at its own files at each start, and puts the originals back when its code was changed. To change the app, as [the license](LICENSE) allows, run it from its source or build your own; the block only closes xkillerclan.com for that copy.

### Activation

xKiller Clan turns activation on or off on xkillerclan.com, for everybody at once. While it is off, no install has an ID there and nobody can be blocked.

While it is on, every install activates itself, for free and without an account. Setup and About show a line about it. The app asks again at each start and once a day if it may go on. Without the internet, in offline mode or when the website is away, everything works all the same, and the app tries again later.

### What is free can change

xKiller Clan decides on xkillerclan.com which parts are free, for everybody at once and never for one person. A part that is no longer free shows a lock and says why. Your servers and your files stay as they are. Starting and stopping your server, updates of the app and getting your files back always stay free.

A part can also be paused for everybody, for example when a new Palworld broke it. The app tells you about every change, with the reason.

The app looks at each start, every few minutes to once a day, when it checks for updates, and when you press **Check activation** under About. Every answer is signed by the website, and the app ignores one that is not.

### Messages, and a website that was hacked

xkillerclan.com can send a short message with a small picture to everybody, for example at Christmas. You can turn that off under Alerts. Nothing in a message can be clicked, opened or run.

When a message, a picture or an update looks like somebody broke into the website, the app stays away from it for 48 hours, tells you, and then looks again. Your server and your license go on.

### Paid links

xkillerclan.com can have a page with links that pay xKiller Clan a commission. The app only points to it, says that the links are paid, and has a switch to hide that. Using them does not make your use commercial, and changes nothing about what is free.

### What the website hears

| When | What is sent |
|---|---|
| At each start, and every few minutes to once a day | A question for the switches and messages, with nothing about you in it |

Only while activation is on, and without a license:

| When | What is sent |
|---|---|
| At each start and once a day | A random ID of this install, a mark of the computer, the version of the app, and a fingerprint of its files |
| When files of the app were changed | Also the names of those files |
| When you report a false alarm or ask to be unblocked | Also the kind of sign, the text it was found in, and your note |
| From the second reminder on | Also the kinds of signs, how many reminders there were, and if they were ignored |

The mark of the computer is made from the ID that Windows, Linux or macOS gave it. It is scrambled with a key of this app, so the real one never leaves the computer and nobody can find it out. It stays the same when the app is installed again.

The website sees your IP address as well, as every website does. It never gets your name, passwords, players, folders or settings. Nothing is sent in offline mode, or with a license from a product key that begins with `XKPAL-`. When the website cannot be reached, nothing changes.

## The legal part

The app is under the [PolyForm Noncommercial License 1.0.0](LICENSE). In addition, xKiller Clan, the licensor, permits every use listed under "Always free" above. From version 3.7.0 on, [changes that are shared come back](SHARE-BACK.md).

Every other use needs written permission from xKiller Clan. An active product key that we gave out is that permission, for the person or company it was made for, on the computer where it is entered.

Copies of version 2 published here before that license was added, on December 27, 2026, were under the MIT License and stay under it. The older versions in the history were made by Andrew Rutherford, who keeps all rights to them.

Before the first use, the app also shows its [user agreement](src/xkpal/assets/agreement.md), and you accept it there or in the installer. For what is free and what needs a license, it points to this page.

A license covers this app and nothing else. A business also has to look at these:

- **Palworld:** [its agreement](https://eula.pocketpair.jp/eula-pdf/common/eula_20250318_en.pdf) allows personal, noncommercial use, and names internet cafés, gaming centers and renting out as not allowed. Ask Pocketpair first.
- **Steam:** [its agreement](https://store.steampowered.com/subscriber_agreement/) is for personal, noncommercial use too. The server is downloaded with Valve's SteamCMD, so ask Valve as well.
- **VirusTotal:** a free key is [for private use only](https://docs.virustotal.com/reference/public-vs-premium-api). A business needs a premium key, or another scanner.

[The work of others](THIRD-PARTY.md) lists everything else, all of which a business may use.
