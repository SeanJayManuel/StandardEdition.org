"""Fetch articles from news RSS feeds and straight from government sources.

Fetchers (set per source in sources.yaml with `fetcher:`):
  rss               any RSS/Atom feed (news outlets, White House, govinfo)
  federal_register  Federal Register API, no key needed; filter by document type and significance
  congress          Congress.gov API, needs a free key in CONGRESS_API_KEY (api.congress.gov/sign-up);
                    keeps only bills with a meaningful action (passed, signed, vetoed...)

Feeds are read only where the site's robots.txt allows it (robots.py). A source that
fails in a way that often passes is tried once more, after all the others.
"""

from __future__ import annotations

import hashlib

import html
import http.client
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.sax
from calendar import timegm
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser

from .db import Article
from .robots import Robots, RobotsUnread
from .sources import Source

USER_AGENT = "StandardEditionBot/0.1 (daily digest; links to every source)"
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
STALE_AFTER_DAYS = 14
# Seconds.
TIMEOUT = 20          # for each wait on a site, so a slow one can take longer in all
RETRY_PAUSE = 10      # before second tries, for a site that's briefly unwell
RETRY_PAUSE_MAX = 30  # the longest Retry-After we'll wait for


@dataclass
class FeedHealth:
    source_id: str
    ok: bool
    items: int
    error: str | None = None
    newest: str | None = None   # ISO date of the newest item
    stale: bool = False         # newest item older than STALE_AFTER_DAYS
    retry_after: int | None = None  # seconds to wait before another try; None if it isn't worth one


def clean(text: str | None, limit: int = 600) -> str:
    """Strip HTML, collapse whitespace, and trim. We only keep a short snippet."""
    text = html.unescape(TAG_RE.sub(" ", text or ""))
    text = WS_RE.sub(" ", text).strip()
    return text[:limit]


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _noon_utc(day: str) -> str:
    """'2026-11-04' -> '2026-11-04T12:00:00+00:00' for sources that only give a date."""
    return f"{day[:10]}T12:00:00+00:00"


def _get_json(url: str, params: dict) -> dict:
    query = urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


# ---------------------------------------------------------------- RSS

def _published(entry) -> str:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return _iso(datetime.fromtimestamp(timegm(t), tz=timezone.utc))
    return _iso(datetime.now(timezone.utc))


class AskFirst(urllib.request.BaseHandler):
    """Checks robots.txt before each request for a feed, including any it's redirected to."""

    def __init__(self, robots: Robots):
        self.robots = robots

    def http_request(self, request):
        self.robots.check(request.full_url)
        return request

    https_request = http_request


class Answer(urllib.request.BaseHandler):
    """Adds what feedparser leaves out: a time limit, and noticing an error status.
    It parses a 403 or 503 page like any other, and calls it malformed XML."""

    error: urllib.error.HTTPError | None = None

    def http_request(self, request):
        request.timeout = TIMEOUT
        return request

    def http_response(self, request, response):
        if response.status >= 400:
            self.error = urllib.error.HTTPError(request.full_url, response.status, response.reason, response.headers, None)
        return response

    https_request, https_response = http_request, http_response


def fetch_rss(src: Source, since: datetime, robots: Robots | None = None) -> list[Article]:
    answer = Answer()
    parsed = feedparser.parse(src.url, agent=USER_AGENT, handlers=[AskFirst(robots or Robots(USER_AGENT)), answer])
    problem = answer.error or (parsed.get("bozo") and parsed.get("bozo_exception"))
    if problem and not parsed.entries:
        raise problem
    out = []
    for e in parsed.entries:
        url, title = e.get("link"), clean(e.get("title"), 300)
        if url and title:
            out.append(Article(src.id, url, title, clean(e.get("summary") or e.get("description")), _published(e)))
    return out


def _fetch_sections(src: Source, since: datetime, robots: Robots) -> tuple[list[Article], str | None, int | None]:
    """Keep one copy of each link even when it appears in several sections. Also returns
    what went wrong, and the wait before another try if one could help."""
    by_url, errors, waits = {}, [], []
    for url in [src.url, *src.params["extra_feeds"]]:
        try:
            articles = fetch_rss(replace(src, url=url), since, robots)
        except Exception as exc:  # other sections may still be readable
            errors.append(f"{url}: {exc}")
            waits.append(_retry_after(exc))
            continue
        if not articles:
            errors.append(f"{url}: no items")
        for article in articles:
            by_url.setdefault(article.url, article)
    return list(by_url.values()), "; ".join(errors) or None, max((w for w in waits if w is not None), default=None)


# ---------------------------------------------------------------- Federal Register

FR_API = "https://www.federalregister.gov/api/v1/documents.json"
FR_FIELDS = ["title", "abstract", "html_url", "publication_date", "agencies", "type", "document_number"]


def federal_register_items(data: dict, source_id: str) -> list[Article]:
    out = []
    for doc in data.get("results", []):
        agencies = ", ".join(a.get("name", "") for a in doc.get("agencies", []) if a.get("name"))
        summary = clean(doc.get("abstract") or "")
        if agencies:
            summary = f"{doc.get('type', 'Document')} from {agencies}. {summary}".strip()
        out.append(Article(source_id, doc["html_url"], clean(doc["title"], 300), summary[:600],
                           _noon_utc(doc["publication_date"])))
    return out


def fetch_federal_register(src: Source, since: datetime) -> list[Article]:
    p = src.params
    params = {
        "conditions[publication_date][gte]": since.date().isoformat(),
        "conditions[type][]": p.get("types", ["RULE"]),
        "per_page": 100,
        "order": "newest",
        "fields[]": FR_FIELDS,
    }
    if p.get("significant"):
        params["conditions[significant]"] = 1
    return federal_register_items(_get_json(FR_API, params), src.id)


# ---------------------------------------------------------------- Congress.gov

CONGRESS_API = "https://api.congress.gov/v3/bill"
CONGRESS_PAGE = 250       # the most the API returns at once
CONGRESS_MAX_BILLS = 5000  # a limit on a runaway loop, far above a day's changes
# Only actions a general reader would want to know about. Introductions and
# committee referrals happen by the hundred every day; they are skipped.
SIGNIFICANT_ACTION = re.compile(
    r"became public law|signed by (the )?president|presented to (the )?president|vetoed|veto message"
    r"|passed (the )?(house|senate)|passed/agreed to in (house|senate)|agreed to in (the )?(house|senate)"
    r"|cloture .*(invoked|not invoked)|failed of passage|conference report",
    re.I,
)
BILL_PATH = {
    "HR": "house-bill", "S": "senate-bill",
    "HJRES": "house-joint-resolution", "SJRES": "senate-joint-resolution",
    "HCONRES": "house-concurrent-resolution", "SCONRES": "senate-concurrent-resolution",
    "HRES": "house-resolution", "SRES": "senate-resolution",
}
BILL_LABEL = {"HR": "H.R.", "S": "S.", "HJRES": "H.J.Res.", "SJRES": "S.J.Res.",
              "HCONRES": "H.Con.Res.", "SCONRES": "S.Con.Res.", "HRES": "H.Res.", "SRES": "S.Res."}


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def bill_summary(data: dict) -> str:
    """The newest Congressional Research Service summary, labeled with the bill
    version it describes, which may be older than the bill's latest action."""
    summaries = sorted(data.get("summaries", []), key=lambda s: s.get("updateDate", ""))
    if not summaries:
        return ""
    latest = summaries[-1]
    return clean(f"Congressional Research Service summary ({latest.get('actionDesc', 'latest')}): {latest.get('text', '')}", 1200)


def congress_items(data: dict, source_id: str, since: datetime, summary_for=lambda bill: "") -> list[Article]:
    """`summary_for` is only called for bills that are kept, since each one is a request."""
    out = []
    for b in data.get("bills", []):
        action = b.get("latestAction") or {}
        text, day = action.get("text", ""), action.get("actionDate", "")
        if not day or day < since.date().isoformat() or not SIGNIFICANT_ACTION.search(text):
            continue
        btype, number, congress = b.get("type", "").upper(), b.get("number", ""), int(b.get("congress", 0))
        if btype not in BILL_PATH:
            continue
        url = f"https://www.congress.gov/bill/{_ordinal(congress)}-congress/{BILL_PATH[btype]}/{number}"
        label = f"{BILL_LABEL[btype]} {number}"
        summary = " ".join(filter(None, [clean(f"Latest action on {day}: {text}"), summary_for(b)]))
        event_id = hashlib.sha256(f"{day}:{text}".encode()).hexdigest()[:20]
        out.append(Article(source_id, url, clean(f"{label}: {b.get('title', '')}", 300), summary, _noon_utc(day), event_id=event_id))
    return out


def fetch_congress(src: Source, since: datetime) -> list[Article]:
    key = os.environ.get("CONGRESS_API_KEY")
    if not key:
        raise RuntimeError("CONGRESS_API_KEY not set (free key: https://api.congress.gov/sign-up/)")
    params = {
        "format": "json",
        "fromDateTime": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "toDateTime": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sort": "updateDate desc",
        "limit": CONGRESS_PAGE,
        "api_key": key,
    }
    bills = []
    for offset in range(0, CONGRESS_MAX_BILLS, CONGRESS_PAGE):
        page = _get_json(CONGRESS_API, {**params, "offset": offset}).get("bills", [])
        bills += page
        if len(page) < CONGRESS_PAGE:
            break

    def summary_for(bill: dict) -> str:
        url = f"{CONGRESS_API}/{bill['congress']}/{bill['type'].lower()}/{bill['number']}/summaries"
        try:
            return bill_summary(_get_json(url, {"format": "json", "api_key": key}))
        except (OSError, ValueError):  # a bill is still a record without its summary
            return ""

    return congress_items({"bills": bills}, src.id, since, summary_for)


# ---------------------------------------------------------------- dispatch

FETCHERS = {"rss": fetch_rss, "federal_register": fetch_federal_register, "congress": fetch_congress}


def _retry_after(exc: Exception) -> int | None:
    """Seconds to wait before trying a failed source again, or None when another try
    wouldn't help: a refusal, a wrong address or a missing key is the same a minute later."""
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code != 429 and exc.code < 500:
            return None
        asked = exc.headers.get("Retry-After", "0")
        # A site that asks for longer than we'd wait isn't asked again. Nor is one that
        # names a date, which is rare.
        return int(asked) if re.fullmatch("[0-9]{1,3}", asked) and int(asked) <= RETRY_PAUSE_MAX else None
    if isinstance(exc, urllib.error.URLError):  # a wrapper around the real problem
        exc = exc.reason
    if isinstance(exc, (PermissionError, ssl.SSLCertVerificationError)) and not isinstance(exc, RobotsUnread):
        return None
    passing = (OSError,  # timeouts and dropped connections
               http.client.IncompleteRead, http.client.BadStatusLine, xml.sax.SAXException, json.JSONDecodeError)
    return 0 if isinstance(exc, passing) else None


def fetch_source(src: Source, since: datetime, robots: Robots | None = None) -> tuple[list[Article], FeedHealth]:
    fn = FETCHERS.get(src.fetcher)
    if fn is None:
        return [], FeedHealth(src.id, False, 0, f"no live fetcher for {src.fetcher!r}")
    error = wait = None
    try:
        if fn is fetch_rss and src.params.get("extra_feeds"):
            articles, error, wait = _fetch_sections(src, since, robots or Robots(USER_AGENT))
        else:
            articles = fn(src, since, robots) if fn is fetch_rss else fn(src, since)
    except Exception as exc:  # network errors, bad URLs, missing keys
        return [], FeedHealth(src.id, False, 0, str(exc), retry_after=_retry_after(exc))
    newest = max((a.published_at for a in articles), default=None)
    stale = bool(newest) and newest < _iso(datetime.now(timezone.utc) - timedelta(days=STALE_AFTER_DAYS))
    # An official source with nothing new today is normal, not an error.
    ok = bool(articles) or src.type == "primary"
    return articles, FeedHealth(src.id, ok, len(articles), error or (None if ok else "no items"),
                                newest[:10] if newest else None, stale, wait)


def fetch_all(sources: dict[str, Source], since: datetime | None = None) -> tuple[list[Article], list[FeedHealth]]:
    since = since or datetime.now(timezone.utc) - timedelta(days=2)
    robots = Robots(USER_AGENT)  # shared, so each site's file is read once
    results = {key: fetch_source(src, since, robots) for key, src in sources.items()}
    retry_failed(sources, results, since, robots)
    return [a for articles, _ in results.values() for a in articles], [h for _, h in results.values()]


def retry_failed(sources: dict[str, Source], results: dict[str, tuple[list[Article], FeedHealth]],
                 since: datetime, robots: Robots) -> None:
    """Try the sources worth another try once more, replacing their results. One bad
    minute at one outlet can otherwise leave its whole side of the day unknown.

    Every one gets its try, however long that takes. Stopping early would skip whoever
    comes last in the list, and outlets are listed by side."""
    failed = {key: h for key, (_, h) in results.items() if h.retry_after is not None}
    if not failed:
        return
    time.sleep(max(RETRY_PAUSE, *(h.retry_after for h in failed.values())))
    robots.forget_unread()
    for key, first in failed.items():
        second = fetch_source(sources[key], since, robots)
        if second[1].items < first.items:  # some sections worked the first time, fewer now
            continue
        results[key] = second
        if second[1].ok and not second[1].error:
            print(f"  source read on the second try: {key}: the first said {first.error}")


def load_fixtures(path: Path) -> list[Article]:
    data = json.loads(Path(path).read_text())
    return [
        Article(
            source_id=a["source_id"],
            url=a["url"],
            title=a["title"],
            summary=a.get("summary", ""),
            published_at=a["published_at"].replace("Z", "+00:00"),
        )
        for a in data["articles"]
    ]
