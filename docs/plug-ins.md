# Plug-ins for your own control panel

A plug-in adds a page to the control panel. It is a folder with a `plugin.json` and its own files, or a zip of that folder. There is a finished one in [plug-in-example](plug-in-example): it shows who is playing and sends ready-made messages.

To add it, open the app, then **Remote control**, **Your website**, **Plug-ins**, **Add a plug-in**, and choose the `plugin.json` or the zip. Only somebody at the computer can do that, never somebody on the site. Adding a newer version replaces the old one.

## plugin.json

| Name | What it is |
|---|---|
| `name` | The name in the menu, up to 40 characters. It needs letters or numbers from a to z and 0 to 9. |
| `version`, `author`, `help` | Shown in the app before somebody uses it. |
| `page` | The page to open. `index.html` when it is left out. |
| `icon` | The name of a file in [icons](../src/xkpal/assets/icons) without `.svg`, such as `megaphone`. Any other name gives a puzzle piece. |
| `rights` | What it wants to do. See below. |

Files may be `.html`, `.css`, `.js`, `.json`, `.svg`, `.png`, `.jpg`, `.webp`, `.woff2` and `.txt`, together up to 400 files and 40 MB. Everything else is left out.

## What it can and cannot do

The page runs in a closed frame. It cannot see who is signed in, any password, the other pages, or the internet. It asks the site around it, and the site checks two things each time: that `plugin.json` names the right, and that the person who is looking has it. A viewer cannot restart the server through a plug-in.

Send a message to `parent` with a number of your own, the question, and what it needs:

```js
parent.postMessage({ id: 1, ask: "say", with: { message: "Hello" } }, "*");
```

The answer comes back with the same number, as `{ id, answer }` or `{ id, problem }`. At most four questions can run at once.

| Question | Right | What it needs |
|---|---|---|
| `state` | `view` | Nothing. How the server is doing now. |
| `graph` | `view` | Nothing. Rows of time, processor, memory, players, frames, and a 1 where a pause was just before. |
| `players` | `view` | Nothing. `now` and `past`. |
| `events` | `events` | Nothing. The newest lines of the event log. |
| `say` | `talk` | `message` |
| `save`, `backup` | `save` | Nothing. |
| `start` | `power` | Nothing. |
| `stop`, `restart` | `power` | `minutes`, or nothing for at once. |
| `kick` | `kick` | `player`, and `reason` if you like. |
| `command` | `command` | `text` |

News comes without asking, as `{ news, what }`: `state` and `players` for the right `view`, and `event` for the right `events`.

## Good to know

- Put no password or key in a plug-in. Its files can be read by anybody who can reach the site, also without signing in, because a closed frame cannot show who is signed in. What the page asks for is still only given to people who are signed in and have the right.
- Load scripts and styles from files. A script written inside the page is refused.
- Compare `event.source` with `parent` before you believe a message, as the example does.
- `light-dark()` or `prefers-color-scheme` makes the page fit in both modes.
