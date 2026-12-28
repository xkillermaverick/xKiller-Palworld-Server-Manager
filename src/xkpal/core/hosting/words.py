"""What web servers and the certificate office say, in words that help."""

from __future__ import annotations

import json
import re

RIGHTS = "This system does not let programs use the ports 80 and 443."
TAKEN = "Another program uses port 80 or 443, such as IIS, Apache or Skype."


def refused(strWhy: str) -> str:
    """Why Let's Encrypt gave no certificate."""
    if re.search(r"NXDOMAIN|no valid A records|:dns\b", strWhy):
        return "The name does not lead to this computer yet. After a change at your domain it can take an hour."
    if re.search(r":connection\b|Timeout|refused|:tls\b|:unauthorized\b", strWhy):
        return "Let's Encrypt could not reach this computer. Forward the ports 80 and 443 to it in your router."
    if "rateLimited" in strWhy:
        return "Let's Encrypt gave too many certificates for this name lately. Wait a day."
    return "Let's Encrypt did not give a certificate for this name."


def problem_in(strLine: str) -> str:
    """What is wrong, from one line that a web server wrote, or nothing."""
    try:
        dicLine = json.loads(strLine)
    except ValueError:
        # Caddy writes JSON as soon as it runs. Mistakes before that, and all of nginx and Apache, are plain text.
        strLow = strLine.lower()
        if "permission denied" in strLow or "forbidden by its access permissions" in strLow:
            return RIGHTS if re.search(r"bind|listen|socket|:80|:443", strLow) else ""
        # The numbers are what Windows says: 10048 is a port in use, and 10013 one that is kept for somebody else.
        if re.search(r"address already in use|only one usage of each socket|\b10048\b", strLow):
            return TAKEN
        return TAKEN if re.search(r"\b10013\b", strLow) else ""
    if not isinstance(dicLine, dict) or dicLine.get("msg") != "could not get certificate from issuer":
        return ""
    return refused(str(dicLine.get("error") or ""))
