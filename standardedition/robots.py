"""Does a site's robots.txt let us read an address? Checked before every feed.

Follows RFC 9309: the longest matching rule wins, and Allow wins a tie. A missing
file (any 4xx) allows everything. A file we can't reach allows nothing, because we
can't know what the site asked for. Government APIs are offered to programs, so
only feeds are checked (see ingest.py).

Python's own robotparser isn't used: it takes the first match rather than the
longest, doesn't read `*` or `$`, and treats a 403 as a ban.
"""

from __future__ import annotations

import http.client
import re
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit

BOT = "standardeditionbot"
TIMEOUT = 20
MAX_BYTES = 512 * 1024  # the RFC asks for at least 500 KiB


def rules_for(text: str, bot: str = BOT) -> list[tuple[bool, str]]:
    """The (allowed, path) rules for our bot: its own group if there is one, else `*`."""
    groups: dict[str, list[tuple[bool, str]]] = {}
    agents: list[str] = []
    in_rules = False
    for line in text.lstrip("﻿").splitlines():
        name, sep, value = line.split("#", 1)[0].partition(":")
        name, value = name.strip().lower(), value.strip()
        if not sep:
            continue
        if name == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(value.lower())
            groups.setdefault(value.lower(), [])
        elif name in ("allow", "disallow"):
            in_rules = True
            if value:  # an empty Disallow forbids nothing
                for agent in agents:
                    groups[agent].append((name == "allow", value))
    return groups[bot] if bot in groups else groups.get("*", [])


def _escape(path: str) -> str:
    """One spelling for a path, so `/a b`, `/a%20b` and `/%61%20b` compare equal."""
    def plain(match: re.Match) -> str:
        char = chr(int(match[1], 16))
        return char if re.fullmatch(r"[A-Za-z0-9._~-]", char) else match[0].upper()
    return re.sub("%([0-9A-Fa-f]{2})", plain, quote(path, safe="/%?&=+,;:@!$'()*~-._[]"))


def _matches(pattern: str, path: str) -> bool:
    """`*` is any run of characters and a final `$` is the end of the path."""
    anchored = pattern.endswith("$")
    start, *rest = _escape(pattern[:-1] if anchored else pattern).split("*")
    if not path.startswith(start):
        return False
    at = len(start)
    if not rest:
        return not anchored or at == len(path)
    for part in rest[:-1] if anchored else rest:
        found = path.find(part, at)
        if found < 0:
            return False
        at = found + len(part)
    return not anchored or (path.endswith(rest[-1]) and len(path) - len(rest[-1]) >= at)


def permits(rules: list[tuple[bool, str]], url: str) -> bool:
    parts = urlsplit(url)
    path = _escape((parts.path or "/") + ("?" + parts.query if parts.query else ""))
    hits = [(len(pattern), allowed) for allowed, pattern in rules if _matches(pattern, path)]
    return max(hits)[1] if hits else True


class RobotsUnread(PermissionError):
    """We couldn't read the file, so we don't know. Unlike a refusal, this can pass."""


class Robots:
    """Reads each site's file once a run, or once more after `forget_unread`."""

    def __init__(self, user_agent: str):
        self.user_agent = user_agent
        self._rules: dict[str, list[tuple[bool, str]] | None] = {}

    def check(self, url: str) -> None:
        """Raises if we may not read `url`."""
        parts = urlsplit(url)
        site = f"{parts.scheme}://{parts.netloc}"
        if site not in self._rules:
            self._rules[site] = self._read(site)
        rules = self._rules[site]
        if rules is None:
            raise RobotsUnread(f"couldn't read {site}/robots.txt, so the feed wasn't read")
        if not permits(rules, url):
            raise PermissionError(f"{site}/robots.txt asks bots not to read this address")

    def forget_unread(self) -> None:
        """Ask again for the files we couldn't read. The ones we did read stand."""
        self._rules = {site: rules for site, rules in self._rules.items() if rules is not None}

    def _read(self, site: str) -> list[tuple[bool, str]] | None:
        request = urllib.request.Request(site + "/robots.txt", headers={"User-Agent": self.user_agent})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                return rules_for(response.read(MAX_BYTES).decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            return [] if 400 <= exc.code < 500 else None
        except (OSError, ValueError, http.client.HTTPException):
            return None
