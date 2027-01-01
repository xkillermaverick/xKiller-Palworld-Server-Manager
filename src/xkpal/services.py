"""Addresses run by xKiller Clan. They are not secrets, and no key or password belongs in here."""

WEBSITE = "https://xkillerclan.com"
BASE = f"{WEBSITE}/api/apps/palworld-manager"

# Answers with one JSON object: version, file, size, sha256, sign and notes. The package is the same for every system.
UPDATE_CHECK = f"{BASE}/any"

# The "file" named in that answer is downloaded from under this address.
UPDATE_FILES = f"{WEBSITE}/api/apps/file/"

# The newest version, the logo and the switches. Asked without a key, and nothing about anybody is sent.
SETTINGS = f"{BASE}/settings"
LOGO = f"{BASE}/logo"
# The page with links that pay a commission. Partners such as Namecheap allow those on a website, but not in an app.
PARTNERS = f"{WEBSITE}/partners"
# Pictures of messages to everybody, each under its own SHA-256.
PICTURES = f"{BASE}/picture"

# Signing in. The password is typed on the website only, never in this app.
PAIR = f"{BASE}/pair"
PAIR_LOOK = f"{BASE}/pair/look"
PAIR_PAGE = f"{WEBSITE}/#/pair/"
PAIR_WORDS = "xkillerclan.com/pair"
ME = f"{BASE}/me"
# The picture of whoever is signed in.
FACE = f"{BASE}/face"

# Product keys that the website knows. The other kind is signed, and read without it.
ACTIVATE = f"{BASE}/activate"
ACTIVATE_LOOK = f"{BASE}/activate/look"

# Activation. Every install without a license asks at each start and once a day if it may go on. ``core/identity.py`` says
# what is sent, and docs/website-activation.md what the website does with it.
USE = f"{BASE}/use"

# For both: signing out, or taking the key off this computer.
LEAVE = f"{BASE}/leave"

# Remote control. Nothing is sent there until someone signed in and the person at this computer said yes.
REPORT = f"{BASE}/report"

# Who may speak for the website. Every answer is signed with the secret half, which only the website has, so nobody can
# lead the app to a website of their own. ``core/proof.py`` checks it. Two at once make it possible to change the key.
WEBSITE_KEYS: tuple[str, ...] = ("d901b42c830705e0f32ce35b0cd63263c93bc53d86a04ab67dffa3ce17885d33",)
# Who may sign new versions of this app. That secret is not on the website, so a website that was broken into cannot
# hand out a false update.
UPDATE_KEYS: tuple[str, ...] = ("d0e3c99c1bde9657fb935bc19142c0ccdde35fa2924c3d3521e3a1bbf2fc327f",)

# Who may sign product keys: the public halves, which can only check. ``tools/product_keys.py`` makes the secret half.
KEY_MAKERS: tuple[str, ...] = ("338cb6d97ff33e858ee3950b0239a3750332471d815accd76ec15ff54c0e0d9c",)
# The numbers of keys that count no more, for example after a payment was taken back.
KEYS_TAKEN_BACK: frozenset[int] = frozenset()
