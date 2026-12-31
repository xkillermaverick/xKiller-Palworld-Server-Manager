# Looks and theme files

A theme file gives the app and its control panel other colors and shapes. It is a small text file that anybody can write, change and pass on. A look (`.xktheme`) is the same with everything in it: colors, shapes, the background with its picture or video, and the order of the pages.

## Use one

Open Settings, Appearance. Under Colors are the ready ones: Blossom, Dusk, Ember, Forest, Frost, High contrast, Lagoon, Midnight and Paper. Whoever is signed in also finds the themes of the website's gallery there, marked DLC; one that you use stays on this computer. More, Open look takes in a file from somebody else. It shows what is in it first, and you choose which parts to use. The control panel uses the same look as the app, or colors of its own: Remote control, Your website, Appearance.

More, Save look writes what you see now into one file, as a backup or for a friend.

## Make your own

"New theme file" writes the colors you see into a new file and opens its folder. Change a color, save the file, and the app shows it at once. A mistake never breaks anything: the app says in which line it is, and keeps the standard colors until the file is right again.

The smallest theme has two colors:

```json
{
  "format": 1,
  "name": "Night shift",
  "by": "xKillerMaverick",
  "dark": {
    "window": "#101020",
    "text": "#EEEEFF"
  }
}
```

`"dark"` holds the colors for the dark look and `"light"` those for the light one. A theme can have both or one. Whatever you leave out is worked out from what you gave.

## The colors

Every color is written as `#` and six digits, such as `#4C6FFF`.

| Name | What it is for |
| --- | --- |
| `window` | Behind everything. Needed. |
| `text` | Words. Needed. |
| `panel` | The cards. |
| `side`, `edge` | The list of pages, and the line around it and around the cards. |
| `field` | Boxes to type in. |
| `raised`, `hover` | Buttons, and a button under the pointer. |
| `line`, `hair` | The line around a box, and the thin one between two rows. |
| `soft` | Explanations. |
| `faint` | What cannot be used now. |
| `accent`, `accent_hover`, `on_accent` | Whatever is chosen and the main button, the same under the pointer, and the words on it. |
| `ink` | Links and other colored words. |
| `good`, `warn`, `bad` | What went well, what needs a look, and what went wrong. |
| `danger`, `danger_hover` | Buttons that delete something. |

A group called `"pictures"` inside `"dark"` or `"light"` changes the small pictures in front of the names: `red`, `orange`, `yellow`, `green`, `teal`, `blue`, `indigo`, `purple`, `pink`, `brown`, `gray` and `black`.

## Shapes and background

All of it can be changed under Appearance without a file. In a file it stands in three groups, and whatever you leave out stays as it is:

```json
"shape": { "style": "ios", "cards": 22, "buttons": 12, "icons": "colored", "font": "inter" },
"see_through": { "cards": 26, "side": 38 },
"background": { "kind": "scene", "scene": "aurora", "place": "window", "dim": 20 }
```

| Name | What it can be |
| --- | --- |
| `shape.style` | `auto`, `mac`, `windows`, `gnome`, `ios`, `android` |
| `shape.cards`, `shape.buttons`, `shape.boxes`, `shape.rows` | How round, up to 32, 99, 20 and 24. |
| `shape.chosen` | The chosen page: `soft`, `fill`, `bar`, `gray` |
| `shape.icons` | `plain`, `colored` |
| `shape.font` | `system`, `inter`, `serif`, `mono` |
| `shape.space` | `compact`, `normal`, `roomy` |
| `see_through.cards`, `.side`, `.boxes`, `.buttons` | How much shows through, 0 to 90 |
| `background.kind` | `scene` for a landscape, `file` for the picture or video in the look |
| `background.scene` | `hills`, `snow`, `desert`, `volcano`, `sea`, `aurora`, `space`, `glow` |
| `background.place` | `header` for the dashboard only, `window` for behind everything |
| `background.dim`, `background.blur` | 0 to 90, and 0 to 40 |
| `background.motion`, `background.depth` | `true` or `false` |

## What the app sees to

- Words stay readable. A color for words that is too close to what is behind it is made lighter or darker until it can be read.
- Only colors, numbers and the words above get in. A file cannot bring a font, an address or any code. A picture or video in a look is checked before it is used, so one from a stranger is safe to try.
- A theme file has to be smaller than 64 KB, and a look smaller than 512 MB.

Your files are in the folder `themes` of the app's own folder. A file with the name of a ready theme, such as `midnight.json`, takes its place. For the ready ones see `src/xkpal/assets/themes`, and for the code `src/xkpal/core/themefile.py` and `src/xkpal/core/colors.py`.
