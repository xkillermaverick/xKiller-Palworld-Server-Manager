# Theme files

A theme file gives the app and its control panel other colors. It is a small text file that anybody can write, change and pass on.

## Use one

Open App settings, Appearance. Under Colors are the ready themes: Dusk, Forest, High contrast, Midnight and Paper. "Add a theme file" takes in one from somebody else. The control panel uses the same theme as the app, or one of its own: Remote control, Your website, Appearance.

## Make your own

"Make your own" writes the colors you see into a new file and opens its folder. Change a color, save the file, and the app shows it at once. A mistake never breaks anything: the app says in which line it is, and keeps the standard colors until the file is right again.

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

## What the app sees to

- Words stay readable. A color for words that is too close to what is behind it is made lighter or darker until it can be read.
- Only colors get in. A theme file cannot bring a font, a picture, an address or any code, so one from a stranger is safe to try.
- A file has to be smaller than 64 KB.

Your files are in the folder `themes` of the app's own folder. A file with the name of a ready theme, such as `midnight.json`, takes its place. For the ready ones see `src/xkpal/assets/themes`, and for the code `src/xkpal/core/themefile.py` and `src/xkpal/core/colors.py`.
