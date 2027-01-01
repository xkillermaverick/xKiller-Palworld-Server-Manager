# Rent out servers

**Customers** in the control panel gives other people their own servers: they sign in, see only what is theirs, and invite their friends. You can add customers by hand, or let a shop do it. Then a paid order becomes a customer, an unpaid one is paused, and nobody has to press a button.

Customers and the shop need a [commercial license](../COMMERCIAL-USE.md), which is a product key. Ask Pocketpair as well, who make Palworld.

## Before a shop can reach you

A shop sends messages to your control panel, so the panel needs an address that works from the internet and starts with `https`. Two ways:

- Put the website behind a tunnel or a proxy with a certificate, such as Cloudflare Tunnel, Caddy or HAProxy.
- Give the app a certificate of your own: **Remote control**, **Your own certificate**. One the app made itself is not enough, because a shop does not trust it.

Open the control panel at that address before you set up a shop. The dialogs then show the right addresses to copy.

## Servers for new orders

Set up some servers in advance: **Servers**, **Add server** in the app. Then choose them under **Customers**, **Servers for new orders**. A new order takes the first free one. When none is left the order waits, you are told, and it gets a server as soon as you choose another.

A shop hands out each server only once, because the world of the last customer is still on it. Clear a server before you choose it again.

## Stripe

You need no website for this, only a [payment link](https://docs.stripe.com/payment-links).

1. In the control panel: **Customers**, **Stripe**, **Set up**. Copy the webhook address.
2. In Stripe, open [Webhooks](https://dashboard.stripe.com/webhooks) and create a destination: **Your account**, **Snapshot**, then **Webhook endpoint** with the address you copied. Choose these events:
   - `checkout.session.completed`
   - `checkout.session.async_payment_succeeded`
   - `invoice.paid`
   - `invoice.payment_failed`
   - `customer.subscription.updated`
   - `customer.subscription.deleted`
3. Copy the signing secret from Stripe (it starts with `whsec_`) into the dialog and save.
4. Make a payment link for your product and add [metadata](https://docs.stripe.com/metadata) to it:

| Name | What it means | Without it |
|---|---|---|
| `servers` | How many servers. Needed, because links without it are left alone | |
| `players` | Most players on each server | 32 |
| `people` | How many people the customer can invite | 5 |
| `memory`, `disk` | GB for each server, 0 for no limit | 0 |
| `cores`, `backups` | Processor cores and number of backups for each server, 0 for no limit | 0 |
| `days` | For a single payment: how long it lasts | No end |

5. Under **After payment**, choose to send people to your own page and paste the second address from the dialog. Buyers then make their password right after paying.

What happens later:

| In Stripe | In the app |
|---|---|
| A payment fails and Stripe tries again | You are told. Nothing is paused |
| Stripe gives up | The servers close and the customer is paused |
| Paid after all | The customer can start the servers again |
| The subscription ends | Paused. You decide when to remove the customer |

## When somebody stops paying

Whoever stops paying can still sign in and download the world for 14 days. Another number, or none at all, is on the page **Customers**.

## WHMCS

1. Copy the folder `modules` from `shop/whmcs` into the folder of WHMCS. It adds the module **Palworld (xKiller)**.
2. In the control panel: **Customers**, **WHMCS and others**, **Set up**, **Create key**. The key is shown once.
3. In WHMCS, add a server: the name of your control panel's address as **Hostname**, the type **Palworld (xKiller)**, the key as **Access Hash**, and **Secure** turned on. **Test connection** has to say that it worked.
4. Make a product with this module and fill in **Servers**, **Players** and **People**. **Memory**, **Cores**, **Disk** and **Backups** can stay 0, which means no limit.

WHMCS then makes, pauses, resumes and removes customers by its own rules. Your buyers get a button **Open control panel** on their product page. The first time it leads them to their password, later to the sign-in.

## Paymenter, Blesta and WemX

All three get the same key as WHMCS: **Customers**, **WHMCS and others**, **Set up**, **Create key**. The address is the one of your control panel, with `https`.

| Shop | Copy this | Then |
|---|---|---|
| [Paymenter](https://paymenter.org) 1 | `extensions` from `shop/paymenter` into its folder | **Servers**, new server, extension **Palworld**. Address and key, **Test**. Then choose this server in a product |
| [Blesta](https://www.blesta.com) 5 and later | `components` from `shop/blesta` into its folder | **Settings**, **Modules**, install **Palworld (xKiller)**, **Add control panel**. Then choose the module in a package |
| [WemX](https://wemx.net) | `app` from `shop/wemx` into its folder | Turn on the service **Palworld** and fill in address and key. Then choose it in a package |

In each of them a product has **Servers**, **Players** and **People**, and four limits that can stay 0. Buyers get a button that opens their control panel, the first time with the link for their password.

These three were written from the code of other extensions for the same shops and run with a stand-in of each shop, not yet inside a real one. Tell us when something does not fit.

## Your own shop

Every other shop can send the same messages: `POST` to `/shop/order`, with a small JSON text and a signature.

```json
{"do": "create", "order": "1007", "name": "Clan Wolf", "servers": 1, "players": 32, "people": 5, "email": "wolf@example.com", "once": "f3a9"}
```

| `do` | What happens |
|---|---|
| `test` | Nothing. The answer says that the key is right |
| `create` | A new customer. `servers`, `players`, `people` and `until` (seconds since 1970) are the plan. Each server can also have `memory` and `disk` in GB, `cores` and `backups`. `email` can stay away |
| `change` | Another plan. What you leave out stays |
| `pause` | The servers close. `why` is the reason the customer sees |
| `resume` | The servers can start again |
| `open` | A `link` for the buyer to their panel |
| `look` | How the order is doing |
| `remove` | The customer goes. The servers and their worlds stay with you, turned off |

`order` is your own number for the order, up to 100 letters. Sending `create` twice with the same number makes one customer. `once` can be anything that is different each time, so that two equal messages in the same second have different signatures.

The answer has `order`, `name`, `servers`, `waiting` (how many servers are still missing), `paused`, `joined` (the buyer has a password), and after `create` and `open` also `link`.

The signature goes into the header `X-Palworld-Signature`. It is made of the time, a dot and the exact text you send, with HMAC SHA-256 and your key. A message counts for five minutes and works once.

```php
$strBody = json_encode(['do' => 'look', 'order' => '1007', 'once' => bin2hex(random_bytes(8))]);
$strTime = (string) time();
$strSeal = hash_hmac('sha256', "$strTime.$strBody", $strKey);
$strHeader = "X-Palworld-Signature: t=$strTime,v1=$strSeal";
```

```python
strBody = json.dumps({"do": "look", "order": "1007", "once": secrets.token_hex(8)})
strTime = str(int(time.time()))
strSeal = hmac.new(strKey.encode(), f"{strTime}.{strBody}".encode(), hashlib.sha256).hexdigest()
dicHeaders = {"X-Palworld-Signature": f"t={strTime},v1={strSeal}"}
```

## Emails to your customers

On the page **Customers**: **Emails to customers**. Off until you turn it on. Everybody whose email address is known then hears of five things, each one once:

| Email | When |
|---|---|
| Welcome | A new customer, with the link for the password |
| New password | You press **Reset password** |
| Ends soon | Three days before the paid time is over |
| Paused | The servers were paused, with the reason |
| Back again | They can be used again |

**Edit** changes the words. `{name}`, `{link}`, `{date}`, `{reason}` and `{site}` are filled in, and `{site}` is the name of your brand. The emails go out over the mail server under **Alerts**, **Email** in the app, and the alerts themselves can stay off. Stripe, WHMCS and your own shop send the address along. When WHMCS already writes to your customers, leave this off.

## Your brand

**Servers**, **Your brand** in the app, or a click on the logo in the control panel. Your name and logo then stand on the control panel, on its sign-in page, in the browser's tab and in the app. Your website, your Discord and your help are behind the logo for every customer. The logo can be any picture, and a square one fits best. Colors and the picture behind the sign-in are under **Remote control**, **Your website**, **Appearance**.

## Messages to your own system

The other way round works too: the app tells your system what happens to a server. In the app: **Alerts**, **Other service**, with the address of your system and a **Signing key** of your own, at least 16 letters long. Choose above it which events are sent, such as **The server started**, **The server crashed**, **The server was paused or resumed** and **A backup was made**.

```json
{"server": "Clan Wolf", "kind": "server.crashed", "title": "Server crashed", "detail": "Exit code 3.", "level": "error", "at": 1798761600.5, "by": ""}
```

Each message has the header `X-Palworld-Signature`, made the same way as above. Make the signature of the text you got and compare:

```php
[$strTime, $strSeal] = sscanf($_SERVER['HTTP_X_PALWORLD_SIGNATURE'], 't=%[0-9],v1=%s');
$strBody = file_get_contents('php://input');
$blnReal = hash_equals(hash_hmac('sha256', "$strTime.$strBody", $strKey), $strSeal) && abs(time() - (int) $strTime) < 300;
```

## When it does not work

**Customers** shows for each shop when the last message came and what was wrong with it.

- **Nothing arrived yet:** the address cannot be reached from outside, or it is another one than you copied.
- **The signature is wrong:** the key or the secret is not the one from the dialog.
- **The message is too old, or a clock is wrong:** set the clocks of both computers.

## In the code

`core/business/customers.py` is the list of customers and what belongs to them, `shop.py` turns an order into a customer, `signed.py` checks signatures, and `shops` has one file for each kind of shop. `core/site/shopdoor.py` takes the messages. To add a shop, write a file like `shops/stripe.py` and add it to the list in `shops/__init__.py`.
