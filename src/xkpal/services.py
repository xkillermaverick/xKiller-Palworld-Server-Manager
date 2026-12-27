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

# Signing in. The password is typed on the website only, never in this app.
PAIR = f"{BASE}/pair"
PAIR_LOOK = f"{BASE}/pair/look"
PAIR_PAGE = f"{WEBSITE}/#/pair/"
PAIR_WORDS = "xkillerclan.com/pair"
ME = f"{BASE}/me"

# Product keys.
ACTIVATE = f"{BASE}/activate"
ACTIVATE_LOOK = f"{BASE}/activate/look"

# For both: signing out, or taking the key off this computer.
LEAVE = f"{BASE}/leave"

# Remote control. Nothing is sent there until someone signed in and the person at this computer said yes.
REPORT = f"{BASE}/report"
