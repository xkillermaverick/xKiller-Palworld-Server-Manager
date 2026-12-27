# Signing in with an xKiller account

For whoever builds the website. The app has this ready, and the website has to answer as described here.

It works like signing in on a television: the app shows a short code, the person signs in on the website and says yes there. The app never sees the password, and two-step codes or signing in with Discord keep working, because they stay on the website.

Base address: `https://xkillerclan.com/api/apps/palworld-manager`. Every message is a `POST` with JSON over HTTPS.

## 1. The app asks for a sign-in

`POST /sign-in`

```json
{"machine": "random id of this computer", "computer": "GAMING-PC", "version": "2.0.0"}
```

Answer:

```json
{"id": "32 to 512 random characters", "code": "7KQ2-MXH4", "expires": 600, "every": 5}
```

- `id` is a secret between the app and the website. Never show it on a page.
- `code` has 8 letters and numbers. Leave out look-alikes such as 0, O, 1 and I.
- `expires` is how many seconds the sign-in stays open, 60 to 1800.
- `every` is how many seconds the app waits between two questions, 2 to 30.

## 2. The app opens the page

`https://xkillerclan.com/connect?code=7KQ2-MXH4`

The page asks the person to sign in if needed. Then it shows the code and the computer's name and asks: "Is this code on your screen, and do you want to connect this computer?" with Yes and No.

- `computer` comes from outside, so only ever show it as plain text.
- Protect the Yes button against forged requests, and never accept a yes from the link alone.
- Allow only a few wrong codes for each account and address.

## 3. The app asks if it happened

`POST /sign-in/check`

```json
{"id": "the secret from step 1"}
```

- Not yet: `200` with `{"waiting": true}`.
- Yes: `200` with `{"token": "...", "account": "xKillerMaverick", "every": 20}`, the same answer as `/activate`. Hand the token out once, then forget the sign-in.
- The person said no: `403`.
- Unknown: `404`.
- Too late: `410`.
- Too many questions: `429`.

From then on the token works exactly like one from a product key or a pair code. `/report` and `/leave` stay the same.

If the person signs in but does not allow remote control in the app, the token exists and `/report` is never called.

## Product keys and pair codes

Both go to `/activate` in the field `key`. A product key has 25 letters and numbers in five groups of five. A pair code has 6 to 12 letters and numbers, and arrives without dashes.
