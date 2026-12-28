"""Makes product keys, which are commercial licenses for this app. Only for xKillerMaverick, who has the secret file.

    python tools/product_keys.py                       asks for everything
    python tools/product_keys.py "Wolf Hosting"        a perpetual license
    python tools/product_keys.py "Wolf Hosting" --days 365   a subscription for a year
    python tools/product_keys.py --read XKPAL-…        shows what a key says
    python tools/product_keys.py --new                 makes another secret file

The secret file is ``product-key-maker.pem``, beside this program's folder, in the folder you are in, or where ``--secret``
says. Whoever has it can make keys, so it never belongs into the repository. Every key is written down in
``product-keys.csv`` beside it.
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import date, timedelta
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from xkpal import services  # noqa: E402
from xkpal.core.productkey import NAME, KeyProblem, ProductKey, pack, read, write  # noqa: E402

SECRET, LIST = "product-key-maker.pem", "product-keys.csv"


def find_secret(strGiven: str) -> Path:
    """Where the secret file is."""
    lstPlaces = [Path(strGiven)] if strGiven else [Path.cwd() / SECRET, PROJECT.parent / SECRET, Path.home() / SECRET]
    for pthPlace in lstPlaces:
        if pthPlace.is_file():
            return pthPlace
    raise SystemExit(f"{SECRET} was not found. Put it in this folder, or say where it is with --secret.")


def public_half(objSecret: Ed25519PrivateKey) -> str:
    """The half that belongs into the app."""
    return objSecret.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def new_secret(pthTarget: Path) -> None:
    """Makes a secret file and says what belongs into the app."""
    if pthTarget.exists():
        raise SystemExit(f"{pthTarget} is there already. Move it away first, or nobody can make keys like the old ones.")
    objSecret = Ed25519PrivateKey.generate()
    bytSecret = objSecret.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    pthTarget.touch(mode=0o600)
    pthTarget.write_bytes(bytSecret)
    print(f"Made {pthTarget}. Keep it safe, and keep a copy.")
    print(f'Its public half: "{public_half(objSecret)}"')
    print("In src/xkpal/services.py, it belongs in KEY_MAKERS for product keys, WEBSITE_KEYS for the website, or")
    print("UPDATE_KEYS for new versions of the app.")


def make(pthSecret: Path, strOwner: str, intDays: int) -> str:
    """Makes a key and writes it down."""
    strOwner = " ".join(strOwner.split())
    if not strOwner or len(strOwner) > NAME:
        raise SystemExit(f"The name needs 1 to {NAME} letters.")
    objSecret = serialization.load_pem_private_key(pthSecret.read_bytes(), None)
    if not isinstance(objSecret, Ed25519PrivateKey) or public_half(objSecret) not in services.KEY_MAKERS:
        raise SystemExit("The app does not know this secret file. Its public half is missing in KEY_MAKERS.")
    pthList = pthSecret.with_name(LIST)
    lstBefore = list(csv.DictReader(pthList.open(encoding="utf-8", newline=""))) if pthList.exists() else []
    intNumber = max((int(dicOne["number"]) for dicOne in lstBefore), default=0) + 1
    objKey = ProductKey(intNumber, strOwner, date.today() + timedelta(days=intDays) if intDays else None)
    bytText = pack(objKey)
    strKey = write(bytText, objSecret.sign(bytText))
    # What the app will say about it is asked before the key is handed out.
    if read(strKey) != objKey:
        raise SystemExit("The key could not be read back.")
    with pthList.open("a", encoding="utf-8", newline="") as filList:
        objWriter = csv.writer(filList)
        if not lstBefore:
            objWriter.writerow(("number", "name", "made", "last day", "key"))
        objWriter.writerow((intNumber, strOwner, date.today(), objKey.dtmLast or "", strKey))
    return strKey


def ask() -> tuple[str, int]:
    """Asks for what a key needs."""
    strOwner = input("Who is the key for? ").strip()
    strKind = input("Subscription or perpetual? Type s or p. ").strip().lower()
    if strKind[:1] == "p":
        return strOwner, 0
    if strKind[:1] != "s":
        raise SystemExit("Type s for a subscription, or p for a perpetual license.")
    strDays = input("For how many days? Leave it empty for a year. ").strip() or "365"
    if not strDays.isdigit() or not int(strDays):
        raise SystemExit("That is not a number of days.")
    return strOwner, int(strDays)


def main() -> None:
    """Does what was asked for."""
    objParser = argparse.ArgumentParser(description="Makes product keys for the xKiller Palworld Server Manager.")
    objParser.add_argument("name", nargs="?", default="", help="who the key is for")
    objParser.add_argument("--days", type=int, default=0, help="how long it counts, without an end when left out")
    objParser.add_argument("--secret", default="", help="where the secret file is")
    objParser.add_argument("--read", metavar="KEY", help="show what a key says")
    objParser.add_argument("--new", action="store_true", help="make another secret file")
    objAsked = objParser.parse_args()
    if objAsked.new:
        new_secret(Path(objAsked.secret or SECRET))
        return
    if objAsked.read:
        try:
            objKey = read(objAsked.read)
        except KeyProblem as excError:
            raise SystemExit(str(excError)) from None
        print(
            f"Number {objKey.intNumber}, for {objKey.strOwner}, {f'subscription until {objKey.dtmLast}' if objKey.dtmLast else 'perpetual'}"
        )
        return
    pthSecret = find_secret(objAsked.secret)
    strOwner, intDays = (objAsked.name, objAsked.days) if objAsked.name else ask()
    strKey = make(pthSecret, strOwner, max(0, intDays))
    print(f"\n{strKey}\n\nWritten down in {pthSecret.with_name(LIST)}.")


if __name__ == "__main__":
    main()
