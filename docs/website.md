# Your website

The app has a website for your players, with a control panel for you. It runs on the computer of the app and needs no other service. In the app: **Remote control**, **Your website**.

- `/` is the website for visitors.
- `/control` is the control panel. People see there what you allow them. [shop.md](shop.md) is about customers with servers of their own.

A new website only opens on its own computer. Under **Open for** you let in your network or the internet. For that, make an account with a strong password first.

## Make it yours

**Edit website** opens the editor in your browser, already signed in.

- **Add:** drag an element onto the page: words, pictures, videos, cards, rules, a countdown, or something live from the server.
- **Element:** click one on the page to change its words, look and width, and who sees it. It can also show only on phones or only on computers.
- **Pages:** add, sort and copy pages, and say who sees each one.
- **Design:** ready-made designs, theme, font, corners, surfaces, background, name, logo, menu, footer, loading screen and your own CSS.

Changes stay a draft until you choose **Publish**. Thirty earlier versions are kept under **Design**, **Advanced**, **Versions**.

## Elements that show the server

Status, address, players, map, top players, guilds, world settings, mods, next events and numbers. They show what the server says right now. The map shows bases. Players and their names are off there until you turn them on. Top players and playtime need the part **Player history**. **Servers of other games** shows every other server that is open, with its map, its players and, when you turn names on, their ranks.

## Its theme engine

It follows the one of the xKiller Clan website. A theme is a short list of colors, and the app works out the rest: light and dark, and words that stay readable on them. A [theme file](themes.md) made for the app works here too, and your own CSS comes last, so it always wins.

## Move it

**Export** in **Design**, **Advanced** saves the design and its files in one file. **Import** opens that file on another computer. It becomes a draft there, so nothing changes until you publish it.

## What it cannot do, on purpose

- Own scripts. A script could steal the sign-in of whoever looks at it. Pages with code are [plug-ins](plug-ins.md) and run in a closed frame.
- Pictures from other addresses. They would tell that address who visits you. Upload the picture instead.
- Other websites only inside their own frame, and only the ones you put on that page. YouTube and Vimeo play in the version that sets no cookies.

## In the code

`core/site/home.py` writes the pages. `core/site/design` has everything about a design:

| File | What it has |
|---|---|
| `elements.py` | The list of elements and their fields. A new element starts here |
| `check.py` | Lets through only what the list knows. Everything saved, imported or read goes through it |
| `kept.py` | Draft, versions and uploaded files |
| `looks.py` | The style sheet |
| `values.py` | What the live elements show, kept for some seconds so many visitors ask the server only once |
| `seen.py` | Who sees what |
| `outside.py` | Videos and other websites |
| `starts.py` | The ready-made designs |
| `bundle.py` | Export and import |

In `assets/site`, `home` draws the pages for visitors and `maker` is the editor. To add an element, write it in `elements.py`, draw it in `home/content.js` or `home/live.js`, and say in `values.py` what it needs when it is live.
