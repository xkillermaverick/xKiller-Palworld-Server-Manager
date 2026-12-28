# Product keys

A product key is a commercial license. It opens everything that is not free: Customers, the shop, and what you switch off on xkillerclan.com. [What needs one](../COMMERCIAL-USE.md) is on a page of its own.

A key says for whom it is and until when, and is signed. The app checks the signature with the public half of a key pair, so it needs neither the internet nor the website. Only the secret half can make keys.

## Make a key

You need `product-key-maker.pem`, the secret file. Only xKillerMaverick has it.

1. Put the file in the folder that contains this project, or in your user folder.
2. Install what the program needs: `python -m pip install cryptography`
3. Run `python tools/product_keys.py`. It asks who the key is for, and if it is a subscription or perpetual.

The key is on the screen, and also in `product-keys.csv` beside the secret file, with the name and the last day. `python tools/product_keys.py --read XKPAL-…` shows what a key says.

## Keep the secret file safe

- Whoever has it can make keys. Never send it, and never put it in a repository. This one refuses the file, and the list of keys too.
- Keep a second copy somewhere else, for example on a USB stick. Without it, nobody can make keys for the versions that are out.
- If it is stolen, run `python tools/product_keys.py --new --secret new.pem`, put the new public half in `KEY_MAKERS` in `src/xkpal/services.py`, and take the old one out. Old keys stop with the next version of the app, so make new ones for your customers first.

## The other two secret files

They are made the same way, and have nothing to do with licenses.

| File | What it is for | Where it belongs |
|---|---|---|
| `product-key-maker.pem` | Makes product keys | At home, and on a stick |
| `website-signer.pem` | Signs what the website says | On the website, above the public folder, and on a stick |
| `update-signer.pem` | Signs new versions of the app | In the secrets of the repository on GitHub, as `UPDATE_SIGNER`, and on a stick |

If one is stolen, make a new one with `python tools/product_keys.py --new --secret new.pem`, and exchange its public half in `src/xkpal/services.py`: `WEBSITE_KEYS` or `UPDATE_KEYS`.

## Where a key is kept

In `license.txt` in the app's own folder, so one key counts for every server on that computer. The window and the control panel both take it, and a setup without a screen can put the file there. A subscription shows its last day under Settings, About. A perpetual key says so.

## Take a key back

Put its number in `KEYS_TAKEN_BACK` in `src/xkpal/services.py`. The next version of the app no longer accepts it. For customers who pay each month or year, give the key an end date instead.

## What is in a key

`XKPAL-` and then base64 for web addresses, without `=` at the end, of these bytes:

| Bytes | What |
|---|---|
| 64 | The Ed25519 signature of everything that follows |
| 1 | The format, which is 1 |
| 4 | The number of the key |
| 2 | The last day, counted from January 1, 2020. 0 means for good |
| 1 to 240 | The name in UTF-8, at most 60 letters |

Numbers have their largest byte first. Spaces and line breaks in a key do not matter.

## Make keys on a website

PHP can do it with sodium, which every current version has. `$secret` is the secret half in the form sodium wants. Keep it outside the public folder.

```php
function product_key(string $secret, int $number, string $name, ?string $lastDay): string
{
    $days = $lastDay ? intdiv(strtotime("$lastDay UTC") - strtotime("2020-01-01 UTC"), 86400) : 0;
    $text = pack("CNn", 1, $number, $days) . $name;
    $all = sodium_crypto_sign_detached($text, $secret) . $text;
    return "XKPAL-" . rtrim(strtr(base64_encode($all), "+/", "-_"), "=");
}
```

This makes `$secret` from the secret file:

```php
$pem = file_get_contents("product-key-maker.pem");
$seed = substr(base64_decode(preg_replace("/-----.*?-----|\\s/", "", $pem)), -32);
$secret = sodium_crypto_sign_secretkey(sodium_crypto_sign_seed_keypair($seed));
```

## Keys from the website

A key without `XKPAL-` at the start is asked about at `api/activate`, as before. In that answer, and in the one of `api/activate/look`, two fields are new, and both can be left out:

- `commercial`: `false` for a key that is no commercial license.
- `until`: the moment it ends, in seconds since 1970. 0 means never.

The answer about an account knows the same two fields. There, `commercial` has to be `true` for a license.
