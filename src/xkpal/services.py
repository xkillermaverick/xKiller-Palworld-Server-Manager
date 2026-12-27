"""Addresses run by xKiller Clan. They are not secrets, and no key or password belongs in here."""

BASE = "https://xkillerclan.com/api/apps/palworld-manager"

# Answers with one JSON object: version, file, size, sha256, sign and notes.
UPDATE_CHECK = f"{BASE}/windows-x64"

# The "file" named in that answer is downloaded from under this address.
UPDATE_FILES = "https://xkillerclan.com/api/apps/file/"

# Remote control. Nothing is sent there until someone enters a product key and says yes.
ACTIVATE = f"{BASE}/activate"
REPORT = f"{BASE}/report"
LEAVE = f"{BASE}/leave"

WEBSITE = "https://xkillerclan.com"
