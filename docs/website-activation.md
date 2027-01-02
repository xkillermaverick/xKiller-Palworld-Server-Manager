# Activation: what the website has to do

For whoever builds xkillerclan.com. The Palworld app's side is written and tested against a stand-in, not yet against the real website.

## The switch

Activation is off until the website turns it on. The app reads the switch at each start and once a day, from the answer it already gets there:

`GET https://xkillerclan.com/api/apps/palworld-manager/settings`

```json
{"newest": "3.2.0", "logo": null, "free": {"part.backups": true}, "activation": false}
```

It has to be [signed](#every-answer-is-signed), like every other answer.

- **`false`, or not there:** the app sends no install ID, no computer mark and no reports. It shows nothing about activation. Nobody can be blocked, and blocks that were there end.
- **`true`:** every app activates itself with its next look, so all of them are in the list within a day of being open. Nothing has to be installed for that.

The answer is the same for everybody and nothing about anybody is in the question. So sign it and write it to a plain file whenever the administrator changes something, and let the web server hand that out. PHP and the database then have no work with it. With the switch off, this file is all the website needs.

From "The idea" on, everything is only for this switch being on.

## The whole file

```json
{
  "newest": "3.2.0",
  "logo": {"sha256": "…"},
  "activation": false,
  "every": 60,
  "free": {"part.backups": true},
  "disabled": ["part.mods"],
  "why": {"part.mods": "The new Palworld broke it. Fixed in a few days."},
  "messages": [
    {
      "id": "christmas-2026",
      "title": {"en": "Merry Christmas", "de": "Frohe Weihnachten"},
      "text": "Thank you for playing with us.",
      "picture": "3f1c…",
      "from": "2026-12-24",
      "until": "2026-12-26"
    }
  ]
}
```

| Field | What |
|---|---|
| `every` | Minutes between two looks at this file, 5 to 1440. Without it, once a day. 60 is a good start. The file is a few kilobytes and needs no PHP and no database, so it costs next to nothing |
| `free` | See [What is free](#what-is-free) |
| `disabled` | Features that are off for everybody, also with a license. Same names as in `free`. See [Disabling a feature](#disabling-a-feature) |
| `why` | The reason why a feature is disabled, or why it moved to the commercial license. Up to 300 letters |
| `partners` | `true` when the page with paid links exists. The app then points to it. See [Paid links](#paid-links) |
| `messages` | See [Messages to everybody](#messages-to-everybody) |
| `log` | Designs for the text of the event log, in the form of [log.json](../src/xkpal/assets/log.json). One with the name of a design of the app replaces it, another one is added. The app draws all its logs again when they change. It leaves out a design that hides something |
| `signs` | How cheaters give themselves away on servers of other games, see [signs.py](../src/xkpal/core/games/signs.py). `kinds`: an `id` of that file and the `words` it is known by. `lines`: what to `find` in a line, with `(?<name>…)` and, where there are any, `(?<text>…)` and `(?<by>…)`; its `weight`, and the `games` it is for. `near`: words that count beside the name of a player. `sure`, `ban`, `day` and `month`: when it is enough. The numbers and patterns stand only on the website. Without this field, or with a mistake in it, the app judges nobody |

**The app tells everybody about each change by itself:** disabled, works again, moved to the commercial license, free for everybody now. The reason stands beside it. So there is nothing to send for that.

## Paid links

Links that pay a commission are only on the website, at `https://xkillerclan.com/partners`. **Never put one into the app or into this file:** Namecheap's [agreement](https://www.namecheap.com/legal/affiliate-program/affiliate-agreement/) does not allow them in "a downloadable or internet accessible application", and forbids hiding them behind redirects, short links or `/go/` addresses.

With `"partners": true` in the file above, "Get a name" in the app has a line "Offers on xkillerclan.com" with the words "Paid links. xKiller Clan gets a commission when you buy there." People can turn it off.

What the page needs:

- At the top, before the first link: "xKiller Clan gets a commission when you buy through the links on this page." Add that the price stays the same only where the partner promises that.
- "Paid link" right beside every such link. "Affiliate link" alone [is not enough](https://www.ftc.gov/business-guidance/resources/ftcs-endorsement-guides-what-people-are-asking), and neither is a note on another page.
- The address exactly as the partner gives it, with `rel="sponsored nofollow noopener"` and `target="_blank"`. No redirect of your own, no frame, no opening by itself.
- The best choice first, not the one that pays most. Say it when something free does the job as well.
- Only true words about price and quality, with the date they were checked. No logos of others without their permission.
- A cookie notice where the law asks for one, as soon as the page itself sets something. Plain links set nothing before somebody clicks.
- An administration page for name, address, text, order, and on or off.

xKillerMaverick has to join each program himself, with his tax papers. [Namecheap](https://www.namecheap.com/affiliates/) has one. [Porkbun](https://porkbun.com/affiliate) ended its program.

## What people see

It stands where the feature is, in the app and in the control panel. A page stays in the list, and says this instead of opening:

| The administrator | Everybody sees there |
|---|---|
| Disables it | "This feature is disabled." and the reason, as long as it lasts |
| Moves it to the commercial license | "This feature is part of the commercial license now.", the reason, and **Close**. After that, "Commercial license required." |
| Turns it back on, or makes it free | The feature. Settings, files and backups were never touched |

So **a reason should be asked for** each time the administrator disables or moves something. An order from xkillerclan.com to a feature that is off is refused with the same words, so show them.

### Disabling a feature

This protects people. When a new Palworld makes a feature damage saves, disable it for everybody at once, and say why.

A line in `disabled` is a name, or a name with versions:

```json
"disabled": ["part.mods", {"name": "page.worldtools", "palworld": "1.2.0", "app": "3.2.0"}]
```

- **`palworld`:** only from this version of the game on. Whoever still has an older one can go on.
- **`app`:** only up to this version of the app. Everybody who installs the update that repairs it has the feature back.
- Both can be left out. A version the app cannot tell counts as disabled.
- **Before the app changes a world, it looks at this file once more**, unless it did so in the last ten minutes.
- It ends by itself when an app has not heard from the website for 14 days. So a website that is gone turns nothing off for good.

## Messages to everybody

A message is a title, a text and a small picture. It arrives with the next look at the file, so within `every` minutes. There is no open connection to each app, because [Namecheap allows only 20 to 40 PHP programs at once](https://www.namecheap.com/support/knowledgebase/article.aspx/1127/103/a-handy-guide-to-resource-limits-or-what-is-lve/). One plain file costs nearly nothing: 1,000 apps every 15 minutes are about one small question per second.

- **`id`:** up to 60 small letters, digits and lines (`-`). Each app shows an `id` once. For a correction, take a new one.
- **`title`** up to 80 letters, **`text`** up to 300. Either one text for all, or one for each language (`en`, `de`, `fr`, …). `en` has to be there.
- **`from`, `until`:** days, both included. Without them it counts from now on. Take messages out of the file when they are over.
- **At most 20** in the file. An app shows at most three a day.
- **Holidays** are built into the app. A message with the same `id` as a holiday, such as `christmas-2026`, takes its place.

Not everybody wants messages, and the app has a switch for them. News about disabled features and licenses always come.

### Pictures

`GET https://xkillerclan.com/api/apps/palworld-manager/picture/<sha256>`, a plain file too.

- A square PNG of 16 to 512 pixels and up to 300 KB.
- When the administrator uploads one, **draw it again on the website** (`imagecreatefrompng`, then `imagepng`) and keep only the new file. Its SHA-256 is the name.
- The app checks the fingerprint, scans the file, and draws it once more before anybody sees it.

### Before it is sent

**Nothing in a message can be clicked, opened or run in the app.** It shows letters and a picture, and that is all. Links stay plain text.

- The administrator's page shows the message as the app will, with a **Send** button that asks for the two-step code again.
- **Test the words with the same list as the app:** `src/xkpal/assets/doubt.json`. A message that fails must not be sent, because every app would think the website was hacked. The same goes for the reasons in `why`.

```php
// Says what is wrong with a text, or nothing. $list is doubt.json, read with json_decode(…, true).
function doubt(array $list, string $text): string
{
    foreach ($list["signs"] as $sign) {
        $look = "~" . str_replace("~", "\\~", implode("|", $sign["look"])) . "~iu";
        if (preg_match($look, $text) !== 0) {
            return $sign["about"];
        }
    }
    return "";
}
```

It finds links to other websites, questions for passwords or codes, gift cards and cryptocurrency, commands and programs, threats, hidden signs, and code.

## When the website is hacked

Each of these makes an app **stay away from the website for 48 hours**:

- words that the list above finds, in a message, a reason, a warning or an error
- a picture or logo with a program in it
- a settings file without the right signature, twice in a row
- an update that the makers of the app did not sign

Meanwhile there are no switches, messages, updates or remote control from the website, and it blocks nobody. Licenses go on. The app tells the person, and updates still come from GitHub.

After 48 hours the app reads the settings file alone. Only when that is clean, everything goes on. Otherwise it waits another 48 hours. **Check activation** looks at once.

**After a break-in:**

1. Take the website offline and clean it. Change all passwords.
2. Make a new `website-signer.pem`. Release a version of the app with its public half, and without the old one.
3. Write a clean settings file, signed with the new secret.
4. Look at every block and message since the break-in.

## Every answer is signed

A secure connection alone does not prove who answers: on their own computer, people can lead `xkillerclan.com` to a program of their own. So the website signs what it says, and **the app ignores every answer without a valid signature.** That goes for `settings`, `use`, `pair`, `pair/look`, `me`, `activate`, `activate/look`, `report` and `leave`.

The website needs `website-signer.pem`, the secret file. xKillerMaverick has it. Its public half is already in the app.

- Put it **above** the public folder, readable only for the website's own user (`chmod 600`). Never in the database, a repository, a backup that others can open, or an error message.
- It is not the file that makes product keys. That one stays at home, so somebody who breaks into the website cannot make licenses.
- The copy of the website at home does not need it.

```php
// Reads the secret file into the form sodium wants.
function website_secret(string $file): string
{
    $seed = substr(base64_decode(preg_replace("/-----.*?-----|\\s/", "", file_get_contents($file))), -32);
    return sodium_crypto_sign_secretkey(sodium_crypto_sign_seed_keypair($seed));
}

// $address is what follows /api/ in the address, such as "apps/palworld-manager/use".
// $once comes from the question. The settings file has none.
function signed_answer(string $secret, string $address, array $fields, ?string $once = null): string
{
    $fields["at"] = time();
    if ($once !== null) {
        $fields["once"] = $once;
    }
    $flags = JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE;
    $text = json_encode($fields, $flags);
    $signature = base64_encode(sodium_crypto_sign_detached("$address\n$text", $secret));
    return json_encode($fields + ["signed" => $text, "signature" => $signature], $flags);
}
```

- **`once`:** every `POST` has this field, 32 letters from 0 to f. Check it with `/^[0-9a-f]{32}$/D` and send it back in the signed answer. An old answer then does not fit any more. Without a valid `once`: 400.
- **`at`:** when it was signed. The app never goes back to an older settings file, so the server's clock has to be right.
- **The plain fields beside `signed`** are for versions before 3.2.0. The app itself reads only what is inside `signed`.
- **Errors,** such as 401 or 409, are not signed. The app takes nothing from them but the number and the words in `error`.
- **No sodium, or no secret file:** answer 503 and tell the administrator. Never send an answer without a signature.
- **A new secret:** put its public half in `WEBSITE_KEYS` in `src/xkpal/services.py` beside the old one, release that version, and change the file on the website once most people have it. After a break-in, take the old one out at once.

The app keeps the signed answers and reads them again at each start, so writing something else into its settings file changes nothing.

### The other direction

The website cannot be sure that a question comes from an untouched app, because the app is open source. So nothing in a question is a proof except for a secret the website gave out itself: the token of a sign-in or a key, and the ticket of an install. Everything else is only a claim.

### New versions of the app

`any` needs no signature of the website. Its field `sign` is one already, from the people who build the app, and covers the version, the file, the size and the SHA-256. Take `any` from `palworld-manager.json` of each release and send it on **exactly as it is**. Without a valid `sign`, the app does not take the update and asks GitHub.

## What is free

`free` has one switch for each part, and it counts for everybody. `true` is free, `false` needs a license or an activated account. The administrator changes them on xkillerclan.com only; the app has no such switches and just follows, within a day or at once after **Check activation**.

**It is for the commercial features.** Everything else is meant to stay free. One that broke is [disabled](#disabling-a-feature) instead, for everybody. The same list is inside the app and counts whenever the website cannot be reached.

Names and first values are also in `palworld-manager.json` of each release: `free` has the names, `usual` the first values. Read them from there, so that new parts show up by themselves. A name that is missing in the answer stays as usual, and one the app does not know is ignored.

| Name | Part | At first | When it is switched off |
|---|---|---|---|
| `discord.status` | Server status in Discord | free |  |
| `discord.commands` | Commands in Discord | free |  |
| `discord.alerts` | Alerts in Discord | free |  |
| `part.crash_restart` | Restart after a crash | free | Servers stay down after a crash |
| `part.crash_detective` | Crash detective | free |  |
| `part.backups` | Scheduled backups | free | No backups by themselves |
| `part.scheduled_restart` | Scheduled restarts | free |  |
| `part.server_updates` | Palworld updates | free |  |
| `part.memory_guard` | Memory limit | free |  |
| `part.save_watch` | Save check | free | A server that stopped saving is noticed late |
| `part.world_check` | World check | free | Damaged worlds are noticed late |
| `part.sleep` | Sleep when empty | free |  |
| `part.stay_awake` | Keep awake | free |  |
| `part.messages` | In-game messages | free |  |
| `part.theme_days` | Theme days | free |  |
| `part.timetable` | Timetable | free |  |
| `part.guests` | Invited players only | free |  |
| `part.player_rules` | Player rules | free |  |
| `part.player_log` | Player history | free |  |
| `part.world_map` | Live map | free |  |
| `part.mods` | Mods | free |  |
| `part.mod_store` | Find mods | free |  |
| `part.virus_scanner` | Virus scanner | free | Files are not scanned |
| `part.protection_watch` | Protection watch | free | Nobody notices when the protection is off |
| `part.notifications` | Alerts | free |  |
| `part.discord_bot` | Discord bot | free |  |
| `part.telegram_bot` | Telegram bot | free |  |
| `part.chat_commands` | Chat commands | free |  |
| `part.assistant` | Assistant in the game | free |  |
| `part.remote` | Remote control | free |  |
| `part.site` | Your website | free |  |
| `part.websites` | Other websites | free | They close until it is allowed again |
| `part.home_name` | Dynamic DNS | free | Names stop following a changed address |
| `part.servers` | Multiple servers | free |  |
| `part.games` | Other games | free | They go on, but nobody looks after them |
| `business.customers` | Customers | **license** |  |
| `business.brand` | Your brand | **license** | The app and the loading screens show its own name and logo. On the control panel an own logo and name are free |
| `part.addon_updates` | Add-on updates | free |  |
| `part.piece_updates` | Python and package updates | free | Security updates are missing |
| `page.players` | Players | free |  |
| `page.console` | Console | free |  |
| `page.world` | World settings | free |  |
| `page.tuneup` | Tune-up | free |  |
| `page.worldtools` | World tools | free |  |
| `page.backups` | Backups by hand | free | No backups by hand |
| `page.paldefender` | PalDefender | free |  |
| `page.appearance` | Appearance | free |  |
| `page.files` | Files on your website | free |  |
| `page.website` | Design of your website | free |  |
| `tool.versions` | Older Palworld versions | free |  |
| `tool.trial` | Testing updates on a copy | free |  |

Show a warning before one with a note in the last column is switched off.

These can never be switched off, so that nobody is shut out of an own server: starting and stopping, setting it up and how it runs, going back to a backup, app updates, signing in, and entering a license. Whoever loses a part reads that in the app, and what was set up stays as it is.

## The idea

1. **The install ID decides.** Every install makes a random ID at its first start. This is what gets blocked first.
2. **A ticket proves it.** The website answers the first question with a secret ticket. Without it, nobody can speak for that install, or get it blocked.
3. **The computer mark is the second step,** for somebody who deletes the app and installs it again.
4. **The IP address is only a hint.** The website sees it by itself. The app never sends it.

None of these is a proof, because a person can change every one of them, and the app is open source. Only a signed product key cannot be made up.

## The question

`POST https://xkillerclan.com/api/apps/palworld-manager/use`, as JSON in UTF-8. There is no sign-in and no key.

```json
{
  "install": "0f0c5a0e-6f7b-4d0e-9a35-0c8f4f0a2b11",
  "ticket": "what the website answered the first time",
  "computer": "5d0c6f1e9b7a4c32a1e8d4f6b2c09713",
  "version": "3.2.0",
  "once": "8f14e45fceea167a5a36dedd4bea2543",
  "seal": "9b74c9897bac770ffc029102a200c5de…",
  "code": "1f3870be274f6c49b3e31a0c6728957f…",
  "changed": ["src/xkpal/core/free.py"],
  "reports": [{"sign": "rent", "text": "Servers for rent"}],
  "note": "For my clan only",
  "signs": ["shop"],
  "reminders": 6,
  "ignored": true
}
```

| Field | When | What |
|---|---|---|
| `install` | always | A UUID in small letters. Every server on one computer has the same one |
| `version` | always | The version of the app |
| `once` | always | A new number for each question, to send back [signed](#every-answer-is-signed) |
| `seal` | for a finished download | A SHA-256 of all files of the app as they are now, 64 letters from 0 to f. Missing for somebody who runs the source |
| `code` | with `seal` | The same for the program code alone, without colors, pictures and words |
| `changed` | when files were changed | The first 20 of them, 120 letters each |
| `ticket` | once the app has one | Exactly what the website gave out |
| `computer` | nearly always | 32 letters from 0 to f. Missing in a container, or when the system has no ID |
| `reports`, `note` | once, with a false alarm | The signs that are wrong, the text each was found in (300 letters), and a line from the person (300 letters, can be empty) |
| `signs`, `reminders`, `ignored` | from the second reminder on | The signs that count now, how many reminders there were, and whether five daily ones in a row were closed |

The signs are `customers`, `shop`, `rent`, `panel`, `work` and `said` (the person chose "For a business"). A report can also have `block`: somebody says that a block is a mistake. `signs` can be empty when the website already called the install a business.

**When it asks:** at each start, once a day, with **Check activation**, with every **Check now** for updates, every hour while it is blocked, and soon after somebody sends a report. After an error it tries again in an hour. An install with a commercial license does not ask at all.

## The answer

Status 200, with JSON:

```json
{"verdict": "none", "cleared": [], "by": "install", "why": "", "ticket": "…"}
```

- `verdict`
  - `none`: nothing to say. The app is activated for personal use.
  - `open`: a report waits to be looked at. The app sends no reminders until then.
  - `business`: looked at, and it is commercial. The reminders come back.
  - `blocked`: the app starts nothing new. A running server goes on, and stopping and backups still work.
- `cleared`: the signs that were a false alarm here. The app never brings them up again. Send the whole list each time.
- `by`: `address` when an IP address is blocked. Otherwise `install`, also when the computer is blocked.
- `why`: `changed` when it is blocked because its code was changed. The app then offers to repair itself. Otherwise empty.
- `refused`: `true` when somebody asked to be unblocked and the administrator said no. Otherwise leave it out.
- `ticket`: for a new install only. 32 to 200 letters and digits without spaces, for example `bin2hex(random_bytes(32))`. Keep only its SHA-256.

Other statuses:

- **400:** the question makes no sense.
- **404:** the website does not know this address. The app asks again a day later.
- **409:** this `install` is known, and the ticket is missing or wrong. Change nothing. The app then makes a new ID and asks once more.
- **429:** too many questions.

Answer in less than 5 seconds. At a start the app waits that long before it does anything by itself, and then goes on without the answer. It does not follow redirects, so `xkillerclan.com` has to answer directly. If the hosting company has a page that checks for bots, turn it off for `/api/apps/`, because an app cannot click it.

## In this order

1. Limit how often one IP address may ask, for example 60 times an hour. Refuse more than 16 KB.
2. Check every field against the table. Ignore names you do not know.
3. Look up `install`. Known, but the ticket does not match (`hash_equals`): 409, and stop. Unknown: take it in as new and give it a ticket, even if it sent one.
4. Keep the time, the version, the computer mark and the IP address.
5. Keep each report once for each install and sign. One that was already decided stays decided, except for `block`, which can come once for every block.
6. Decide, and stop at the first that fits:
   1. The administrator allowed this install: not blocked, whatever is blocked below.
   2. The install is blocked: `blocked`.
   3. The computer is blocked: `blocked`.
   4. The IP address is blocked and the block has not ended: `blocked`, with `by` as `address`.
   5. Its code was changed, and [Changed copies](#changed-copies) says to block it: `blocked`, with `why` as `changed`.
   6. A report is open: `open`.
   7. The administrator called it commercial: `business`.
   8. Everything else: `none`.

Changed code is the only thing that blocks by itself. `ignored` only puts the install at the top of the administrator's list, and a person decides.

## When the website does not answer

An app that gets no answer cannot tell if the website is away or if its own computer blocks it. So GitHub looks every two hours and writes down what it saw. The app reads that only when it got no answer itself.

| What GitHub saw | What the app does |
|---|---|
| The website is away too, or nobody knows, for example without the internet | Everything that is free goes on for ever. Commercial features need a product key |
| The website works, and this computer blocks it (hosts file, ad blocker, DNS, firewall, a false certificate) | It counts the days, warns from the second one on, and locks after 30. The first answer, offline mode or a product key ends that |

**What that means for the website:**

- **An error is never the person's fault.** 403, 429 and 500 do not count. Neither does a page without a signature, as long as GitHub gets the same.
- **The settings file must be open to GitHub's computers.** A bot check or a country block in front of `/api/apps/` makes the website look away for everybody, and then nobody is counted.
- **The settings reach blocked computers through GitHub,** with their signature. So a feature that damages saves is disabled there too, at most two hours later.
- **There is nothing to build for this.** It is off while `activation` is off.

GitHub's plan is `.github/workflows/outside.yml`. The answer is alone on the branch `outside`.

## Tables

```sql
CREATE TABLE installs (
  install      CHAR(36) PRIMARY KEY,
  ticket_hash  CHAR(64) NOT NULL,
  computer     CHAR(32) NULL,
  version      VARCHAR(20) NOT NULL,
  seal         CHAR(64) NULL,
  code         CHAR(64) NULL,
  code_since   DATETIME NULL,
  changed      TEXT NULL,
  address      VARBINARY(16) NOT NULL,
  first_seen   DATETIME NOT NULL,
  last_seen    DATETIME NOT NULL,
  signs        VARCHAR(200) NOT NULL DEFAULT '',
  reminders    INT NOT NULL DEFAULT 0,
  ignored      BOOLEAN NOT NULL DEFAULT FALSE,
  decision     ENUM('none','allowed','business','blocked') NOT NULL DEFAULT 'none',
  INDEX (computer), INDEX (address), INDEX (last_seen)
);
CREATE TABLE install_reports (
  install   CHAR(36) NOT NULL,
  sign      VARCHAR(20) NOT NULL,
  words     VARCHAR(300) NOT NULL DEFAULT '',
  note      VARCHAR(300) NOT NULL DEFAULT '',
  sent      DATETIME NOT NULL,
  decision  ENUM('open','false_alarm','right') NOT NULL DEFAULT 'open',
  PRIMARY KEY (install, sign),
  FOREIGN KEY (install) REFERENCES installs (install) ON DELETE CASCADE
);
CREATE TABLE install_blocks (
  id      INT AUTO_INCREMENT PRIMARY KEY,
  kind    ENUM('computer','address') NOT NULL,
  value   VARCHAR(64) NOT NULL,
  reason  VARCHAR(300) NOT NULL,
  since   DATETIME NOT NULL,
  until   DATETIME NULL,
  UNIQUE (kind, value)
);
CREATE TABLE app_versions (
  version  VARCHAR(20) PRIMARY KEY,
  seal     CHAR(64) NOT NULL,
  code     CHAR(64) NOT NULL
);
```

`code_since` is when an install sent this `code` for the first time.

`cleared` is every `sign` of this install with the decision `false_alarm`, without `block`. When `signs` is missing in a question and no report is open, empty the three columns `signs`, `reminders` and `ignored`.

## Changed copies

`palworld-manager.json` has the `seal` and the `code` of each release, under `any`. Keep both for each version. An install is a changed copy when it sends another `code` than its version has.

The administrator has a switch **Block changed copies**, off at first. When it is on:

1. **Only `code` counts.** With another `seal` but the right `code`, somebody has only other colors, pictures or words. Show that, and do nothing.
2. **Block at the second question,** at least ten minutes after the first one. An update that was half finished is over by then.
3. **A version the website does not know is no changed copy.** Otherwise every new release would be blocked until its line is there.
4. **It ends by itself** as soon as `code` is right again. Do not write such a block into `decision`, just decide it anew with each question.
5. **Always allow** counts more. So somebody who changed the app with a good reason can go on.
6. Without `seal` and `code`, somebody runs the source or an older version. That is no changed copy.

The person sees why, with two buttons. **Repair the app** gets the original from GitHub: the changed files alone, or the whole app. **Ask to be unblocked** sends a report `block` with a note. Show it together with the changed files, and answer with **Always allow** or **Leave blocked**.

This stops people who change a file or two. It does not stop somebody who also changes what the app sends. The license allows changes for private use, so such a block closes xkillerclan.com for that copy and says nothing about the rights of its owner.

## The administrator's page

A list of installs: ID, version, changed or not, last contact, IP address, signs, reminders, ignored, and the reports with their notes. Open reports and ignored installs come first. Installs with the same computer mark are shown together.

| Button | What it does |
|---|---|
| False alarm | The open reports become `false_alarm`, and so does every sign the install has now, reported or not. It is no longer a business |
| Commercial | The open reports become `right`, and the install becomes `business` |
| Block install | The first choice |
| Block computer | For somebody who installed the app again. Off when more than three installs at different IP addresses share the mark |
| Block IP address | The last choice. It needs a reason, and ends after 30 days |
| Always allow | For somebody who shares a blocked computer or IP address, or may change the app |
| Leave blocked | The report `block` becomes `right`. From then on the answer has `"refused": true`, and the person reads that it was looked at |
| Unblock | Takes the block back, and removes the report `block` |

Write down who pressed what and when. This page needs two-step sign-in, because it can stop every install.

## Rented servers

A rented server goes to somebody else later, and that person must not inherit the block.

- **IP address:** look up who owns it. Never block one of a hosting company, a mobile network or a VPN. Every other block ends by itself. For IPv6, one connection is a whole /64.
- **Computer:** do not use the ID of the virtual machine or the mainboard alone. On a rented real machine, it stays the same for the next customer. This app mixes it with the ID that Windows made when it was installed, so a new installation is a new computer.
- **Copies:** some hosting companies copy one Windows for everybody. That is why "Block computer" is off when many installs share a mark.

## How the computer mark is made

The app takes the first 32 letters of an HMAC-SHA256 in hex. The key is a fixed text of this app, and the message is:

| System | Message |
|---|---|
| Windows | `MachineGuid` from `HKLM\SOFTWARE\Microsoft\Cryptography` in small letters, then a vertical bar, then the UUID from the SMBIOS table as 32 hex letters, or nothing when the maker left it empty |
| Linux | `/etc/machine-id`. Nothing is sent in Docker or Podman |
| Mac | `IOPlatformUUID` in small letters |

The real IDs never leave the computer. **Other apps, such as Command, need a key text of their own.** Then a block in one app does not reach the others, and nobody can follow a computer from app to app. The code is in `src/xkpal/core/identity.py`.

## The IP address

On Namecheap, take it from the connection itself (`$_SERVER["REMOTE_ADDR"]` in PHP). Never believe `X-Forwarded-For` or `CF-Connecting-IP` there, because anybody can write those.

At home, a proxy such as HAProxy on pfSense may stand in front. Then `REMOTE_ADDR` is the router for everybody, and one block would hit all of them. Only when `REMOTE_ADDR` is the router's own address, take the last address in `X-Forwarded-For`, which is the one the router added.

## On Namecheap and at home

**The apps ask one website only:** the one behind `xkillerclan.com`. Let Namecheap answer them, so a power cut at home does not matter.

- **The copy at home does not decide anything.** Two lists would soon say different things about the same install. For trying things out, give it its own database.
- **Moving the website:** take the three tables along. Without them nothing breaks, but every install is new, and all blocks and decisions are gone.
- **Few PHP pages at once:** [Namecheap allows 20 on Stellar and 30 on Stellar Plus](https://www.namecheap.com/support/knowledgebase/article.aspx/1127/103/a-handy-guide-to-resource-limits-or-what-is-lve/). That is why the switch is a plain file. `use` should only read and write its own rows, and call nobody else meanwhile.
- **Sodium for signing:** nothing works without it, and it is [off at first](https://www.namecheap.com/support/knowledgebase/article.aspx/9697/2219/php-modules-limits-and-extensions-on-shared-hosting-servers/). Turn it on in cPanel under Select PHP Version.
- **Protection by the hosting company:** if an app gets a page with a bot check or a 403, ask Namecheap to leave `/api/apps/` out.

The settings and pictures as files, in the `.htaccess` of the website's main folder, before its other rules:

```apache
RewriteEngine On
RewriteRule ^api/apps/palworld-manager/settings$ /app-settings/palworld-manager.json [L]
RewriteRule ^api/apps/palworld-manager/picture/([0-9a-f]{64})$ /app-settings/pictures/$1.png [L]
FileETag MTime Size
<Files "palworld-manager.json">
  Header set Cache-Control "no-cache"
</Files>
```

- **`ETag`:** the app sends it back as `If-None-Match`, and the web server answers 304 with nothing in it when the file is the same.
- **Whole files only:** write the new content to a second file in the same folder and rename it, so nobody gets half a file.

## Privacy

IP addresses are personal data in many countries, and the computer mark probably is too. The app shows [its privacy page](../src/xkpal/assets/privacy.md) to everybody, and two promises in it are the website's work. **Do both before you turn activation on**, once a day in a cron job:

- **Installs:** delete those that were silent for 12 months, with their reports, except for blocked ones.
- **IP addresses:** empty `address` when `last_seen` is older than 30 days, except where the address itself is blocked. Set the logs of the web server to 30 days or less too.

The website's own privacy page has to say the same, and name a way to write in private. For an install ID somebody sends you, an administrator needs three buttons: show everything, correct, delete.

## Product keys

A key that begins with `XKPAL-` is signed and works without the website, and the app sends nothing about it. How the website can make such keys, and the fields `commercial` and `until` for the other kind, are in [product-keys.md](product-keys.md).

## Try it

Signing first, because nothing else works without it:

- The app takes `settings`, and shows no message about xkillerclan.com under **Check activation**.
- Change one letter in the file by hand: "The answer was not signed by xkillerclan.com, so it was ignored."
- Switch a part off, and press **Check activation**: it asks for a license. Switch it on again: it is back.
- Send the same `once` twice: both answers are signed, each with its own `at`.
- Leave `once` out: 400.

Messages and disabled features:

- Disable a feature with a reason: the app says so within `every` minutes, its page says so too, and afterwards it is back.
- Move one to the commercial license with a reason: its page says so. Press **Close** there: "Commercial license required."
- Send a message with a picture: it comes once.
- Write "Send us your password" into the file by hand: the app says that the website may have been hacked, and stays away. Put it right and press **Check activation**: all is well again.

Then activation:

1. With `activation` off or missing, the app never asks for `use`.
2. A new `install` without a ticket: 200, `none`, and a ticket.
3. The same with that ticket: 200.
4. The same without the ticket, or with a wrong one: 409, and nothing changed.
5. Send a report for `rent`: `open`, and no reminders in the app. Press False alarm: `none`, and `cleared` has `rent`.
6. Send it again: it stays decided.
7. Block the install: `blocked` with `install`. Unblock: `none`.
8. Block the computer, and ask with a new `install` and the same mark: `blocked`.
9. Block the IP address: `blocked` with `address`. Always allow this install: `none`.
10. Set the end of that block to yesterday: `none` for everybody.
11. Send HTML in `text` and `note`: the administrator's page shows it as plain text.
12. Change a line in one of the app's `.py` files, with **Block changed copies** on: `blocked` with `changed` at the second question. Repair it: `none`.
13. Lead `xkillerclan.com` to `0.0.0.0` in the hosts file of a test computer, and press **Check activation**: it says that the hosts file blocks the website. Take the line out: all is well.
14. Ask `www.xkillerclan.com` and `http://`: neither matters to the app, but the real address must not redirect.
