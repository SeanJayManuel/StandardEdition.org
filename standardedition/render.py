"""Render the reader page. The page is one self-contained HTML file: the page
data is embedded as JSON, and web/core.js and web/app.js filter it by the
reader's settings in the browser."""

from __future__ import annotations

import hashlib
import html
import json
from calendar import Calendar
from datetime import date as Date, datetime, timezone
from itertools import groupby
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from . import config

WEB = config.ROOT / "web"


def load_corrections() -> list[dict]:
    if not config.CORRECTIONS_PATH.exists():
        return []
    data = yaml.safe_load(config.CORRECTIONS_PATH.read_text()) or {}
    return [{k: str(v) for k, v in c.items()} for c in (data.get("corrections") or [])]


def long_date(day: str) -> str:
    d = Date.fromisoformat(day)
    return f"{d:%A, %B} {d.day}, {d.year}"


def updated_line(updated_at: str | None) -> str:
    """When the stories last changed, for pages without scripts. They can't know
    the reader's time zone, so the time names its own. Empty if none was recorded."""
    if not updated_at:
        return ""
    when = datetime.fromisoformat(updated_at)
    try:
        when, zone = when.astimezone(ZoneInfo("America/New_York")), "Eastern time"
    except ZoneInfoNotFoundError:  # no time zone data, as on a bare Windows install
        when, zone = when.astimezone(timezone.utc), "UTC"
    return (f'<p class="hint">Last updated <time datetime="{_escape(updated_at)}">{when:%B} {when.day}, {when.year}, '
            f'{when.hour % 12 or 12}:{when:%M} {"AM" if when.hour < 12 else "PM"} {zone}</time></p>')


def render_page(data: dict) -> str:
    template = (WEB / "index.html").read_text()
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    # Progressive fallback: the daily news remains readable when scripts fail
    # or are disabled. Interactive filtering is an enhancement.
    import re
    fallback = '<noscript><main class="page"><h1>Edition of ' + long_date(data["edition"]) + '</h1>' + updated_line(data.get("updated_at"))
    fallback += '<p>Showing the published edition. Reader settings need JavaScript.</p>'
    for story in data.get("stories", []):
        fallback += '<article class="story"><h2><a href="' + story_path(data["edition"], story["id"]) + '">' + html.escape(story["headline"]) + '</a></h2><ul>'
        fallback += ''.join('<li>' + html.escape(b) + '</li>' for b in story.get("bullets", [])) + '</ul></article>'
    fallback += '<p><a href="/editions/">Past editions</a></p></main></noscript>'
    template = re.sub(r"<noscript>.*?</noscript>", lambda _: fallback, template, flags=re.S)
    return (
        template.replace("__REPO_URL__", html.escape(data["repo_url"]))
        .replace("__BASE_URL__", html.escape(data["base_url"]))
        .replace("/*__CSS__*/", (WEB / "style.css").read_text())
        .replace("/*__CORE__*/", (WEB / "core.js").read_text())
        .replace("/*__EVIDENCE__*/", (WEB / "evidence.js").read_text())
        .replace("/*__BLINDSPOTS__*/", (WEB / "blindspots.js").read_text())
        .replace("/*__SETTINGS__*/", (WEB / "settings.js").read_text())
        .replace("/*__APP__*/", (WEB / "app.js").read_text())
        .replace('"__DATA__"', payload)
    )


def render_service_worker(files: dict[str, bytes]) -> str:
    """web/sw.js for these files, given as address: contents. Its version is a
    fingerprint of the worker and the files, so the same site always gets the
    same worker, and browsers replace theirs only when one of these changes."""
    template = (WEB / "sw.js").read_text()
    fingerprint = hashlib.sha256(template.encode())
    for path, contents in sorted(files.items()):
        fingerprint.update(path.encode() + b"\0" + hashlib.sha256(contents).digest())
    return (template.replace('"__VERSION__"', json.dumps(fingerprint.hexdigest()[:16]))
            .replace('["__FILES__"]', json.dumps(sorted(files))))


def render_offline(base_url: str) -> str:
    """What the service worker shows for a page it has no copy of."""
    body = ('<h1>This page didn’t load</h1><p>We couldn’t reach the site, and this page isn’t saved on your device. '
            'Check your connection and try again, or <a href="/">read the last edition you opened</a>.</p>')
    page = _document("This page didn’t load", "Shown when a page can’t load without a connection.", "/offline/", body, base_url)
    return page.replace('<link rel="canonical"', '<meta name="robots" content="noindex">\n<link rel="canonical"', 1)


def story_path(date: str, story_id: int) -> str:
    """Public citation identity includes the edition date, not just a cache row id."""
    return f"/editions/{date}/stories/{int(story_id)}/"


def story_with_id(snapshot: dict, story_id: int) -> dict | None:
    """The story at this id, or the one it was joined into. Its page names that
    story's address as the canonical one."""
    story_id = snapshot.get("moved", {}).get(str(story_id), story_id)
    return next((s for s in snapshot["stories"] if s.get("id") == story_id), None)


def _escape(value) -> str:
    return html.escape(str(value), quote=True)


def _owner_link(source: dict) -> str:
    owner = source["owner"]
    if not str(owner.get("url", "")).startswith("https://"):
        return _escape(owner["name"])
    return f'<a href="{_escape(owner["url"])}" rel="noopener">{_escape(owner["name"])}</a>'


def _shared_owners(articles: list[dict], sources: dict) -> str:
    """Say when a story's outlets have one owner, from that edition's own source
    list. Editions from before owners were recorded say nothing."""
    owned: dict[str, dict[str, dict]] = {}
    for a in articles:
        source = sources.get(a.get("source_id"), {})
        if source.get("owner") and source.get("type") != "primary":
            owned.setdefault(source["owner"]["name"], {})[a["source_id"]] = source
    notes = []
    for outlets in owned.values():
        if len(outlets) > 1:
            *first, last = [_escape(s["name"]) for s in outlets.values()]
            notes.append(f'<p>{", ".join(first)} and {last} have the same owner, {_owner_link(next(iter(outlets.values())))}.</p>')
    return "".join(notes)


def _source_link(article: dict, sources: dict, owners: bool = False) -> str:
    from urllib.parse import urlsplit
    title = _escape(article.get("title", "Source"))
    url = article.get("url", "")
    if urlsplit(url).scheme in {"http", "https"}:
        title = f'<a href="{_escape(url)}" rel="noopener">{title}</a>'
    source = sources.get(article.get("source_id"), {})
    owner = f'<span class="owner">Owner: {_owner_link(source)}</span>' if owners and source.get("owner") else ""
    return f'<li>{title} <span class="hint">— {_escape(source.get("name", article.get("source_id", "Unknown source")))}</span>{owner}</li>'


# The reader page's sections, in the order of its menu in web/index.html.
SECTIONS = [("Today", "/"), ("All stories", "/#all-stories"), ("Outlets", "/#outlets"), ("Research", "/#research"),
            ("Past editions", "/editions/"), ("How it works", "/#how-it-works"), ("Your feed", "/#your-feed"),
            ("About us", "/#about")]


def _sections(path: str) -> str:
    """The same menu as the reader page. A day or a story is inside Past editions, which
    is marked as the reader's place, but only the calendar itself is that page."""
    def link(name: str, address: str) -> str:
        here = address == "/editions/" and path.startswith(address)
        current = f' aria-current="{"page" if path == address else "true"}"' if here else ""
        return f'<a href="{address}"{current}>{name}</a>'
    return f'<nav class="tabs" aria-label="Sections">{"".join(link(*s) for s in SECTIONS)}</nav>'


def _document(title: str, description: str, path: str, body: str, base_url: str, wide: bool = False) -> str:
    """A complete reading surface, which needs no JavaScript or external asset.
    `wide` uses the full page width, for pages that list things rather than tell one story."""
    css = (WEB / "style.css").read_text()
    canonical = _escape(base_url.rstrip("/") + path)
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_escape(title)} | The Standard Edition</title>
<meta name="description" content="{_escape(description)}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="article">
<meta property="og:title" content="{_escape(title)}">
<meta property="og:description" content="{_escape(description)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{_escape(base_url.rstrip('/'))}/brand/social.png">
<link rel="icon" type="image/png" sizes="32x32" href="/brand/favicon.png?v=3">
<link rel="icon" type="image/svg+xml" sizes="any" href="/brand/favicon.svg?v=3"><style>{css}
.archive-reading {{ max-width: 760px; margin: 0 auto; padding: 32px 20px 64px; }}
.archive-reading.wide {{ max-width: 1180px; padding-inline: var(--gutter); }}
.archive-reading .tabs {{ flex-wrap:wrap; justify-content:space-between; gap:0 12px; margin-top:8px; }}
.archive-reading main > :first-child {{ margin-top:28px; }}
.archive-reading h1 {{ font: 500 clamp(28px,5vw,42px)/1.2 var(--read); overflow-wrap: anywhere; margin:28px 0 12px; }}
.archive-reading .hint + h1 {{ margin-top:8px; }}
.archive-reading h2 {{ font: 500 21px/1.3 var(--read); margin:0 0 8px; }}
.archive-reading section {{ margin-top:32px; }}
.archive-reading section > ul {{ list-style:none; padding:0; }}
.archive-reading article {{ padding-block: 16px; border-bottom: 1px solid var(--line); }}
.archive-reading article h2 {{ font-size:20px; margin:0; }}
.archive-reading article a {{ text-decoration:none; }}
.archive-reading article a:hover {{ text-decoration:underline; }}
.archive-reading li {{ margin-block:8px; overflow-wrap:anywhere; }}
.archive-reading .bullets li {{ margin-block:4px; }}
.archive-reading details {{ border-top:1px solid var(--line); }}
.archive-reading main > details {{ margin-top:20px; }}
.archive-reading footer {{ border-top:1px solid var(--ink); margin-top:32px; }}
.archive-reading .other-days {{ display:flex; flex-wrap:wrap; justify-content:space-between; gap:0 32px; margin-block:16px; border-block:1px solid var(--line); }}
.archive-reading .other-days a {{ display:inline-flex; align-items:center; min-height:44px; }}
.archive-reading .pick-year {{ display:flex; align-items:center; gap:12px; margin-block:24px; }}
.archive-reading .pick-year select {{ font:600 16px/1.2 var(--font); color:var(--ink); background-color:var(--desk); border:1px solid var(--control); border-radius:0; padding:0 38px 0 12px; min-height:44px; }}
.archive-reading .months {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(min(322px,100%),1fr)); gap:32px 32px; align-items:start; }}
.archive-reading .month caption {{ font:600 16px/1.5 var(--font); text-align:left; padding:0 0 4px; }}
/* The menu sits beside the plate where there's room, as on the reader page. */
@media (min-width: 1081px) {{
  .archive-reading.wide header {{ display:grid; grid-template-columns:max-content minmax(0,1fr); column-gap:32px; align-items:end; }}
}}
@media (max-width: 880px) {{
  .archive-reading .tabs {{ justify-content:flex-start; gap:0 18px; }}
}}
@media (min-width: 1040px) {{
  .archive-reading .edition-stories {{ column-count:2; column-gap:48px; }}
  .archive-reading .edition-stories article {{ break-inside:avoid; }}
}}
</style></head><body><div class="archive-reading{' wide' if wide else ''}">
<header><a href="/" class="logo logo-small" aria-label="The Standard Edition" translate="no"><span class="logo-name" aria-hidden="true">Standard<br>Edition</span></a>{_sections(path)}</header>
<main id="main">{body}</main><footer><p>100% transparent. 100% free. Always.</p></footer>
</div></body></html>'''


def _snapshot_articles(snapshot: dict, story: dict) -> list[dict]:
    # Format 2 stores URLs; later formats may store event identifiers. Prefer
    # explicit article snapshots whenever supplied, preserving old archives.
    articles = snapshot.get("articles", [])
    by_key = {a.get("key", a.get("url")): a for a in articles}
    by_key.update({a.get("url"): a for a in articles})
    return [a if isinstance(a, dict) else by_key[a] for a in story.get("articles", [])
            if isinstance(a, dict) or a in by_key]


def _borrowed_headline(story: dict, sources: dict) -> str:
    """Whose title a story runs under, when its headline is an outlet's and not AI-generated."""
    headline = story.get("checks", {}).get("headline", {})
    if headline.get("from") != "outlet" or not headline.get("sources"):
        return ""
    source_id = headline["sources"][0]["source_id"]
    return f" Headline from {sources.get(source_id, {}).get('name', source_id)}."


def _provenance(story: dict) -> str:
    """How a story's summary was made."""
    writer = story.get("written_by", "")
    return ("Sample summary" if writer == "mock" else "Automated fallback summary" if writer == "fallback"
            else "AI-generated summary" if writer else "Summary provenance not recorded")


def _story_body(snapshot: dict, story: dict) -> str:
    date = snapshot["edition"]
    sources = snapshot.get("sources", {})
    parts = [f'<p class="hint">Edition of {_escape(date)}</p>',
             f'<h1>{_escape(story["headline"])}</h1>']
    if snapshot.get("sample") or story.get("written_by") == "mock":
        parts.insert(0, '<p class="note">Sample edition. These stories and outlets are invented.</p>')
    writer = story.get("written_by", "")
    parts.append('<p class="hint">' + _provenance(story) + (f' · {_escape(writer)}' if writer else '') +
                 '.' + _escape(_borrowed_headline(story, sources)) + ' Read the original reporting below.</p>')
    parts.append('<ul class="bullets">' + ''.join(f'<li>{_escape(b)}</li>' for b in story.get("bullets", [])) + '</ul>')
    if story.get("whats_next"):
        parts.append(f'<p class="next"><b>What’s next:</b> {_escape(story["whats_next"])}</p>')
    checks = story.get("checks", {})
    method = checks.get("method", "")
    label = "Number presence was checked; this does not establish that a claim is true."
    if method == "numbers+model":
        label += " A model also checked the summary against source text."
    elif "failed" in method:
        label += " The model check did not complete."
    elif not method:
        label = "No verification details were recorded for this edition."
    parts.append(f'<details><summary>How this summary was checked</summary><p>{_escape(label)}</p>')
    if checks.get("dropped"):
        parts.append('<p>Removed statements:</p><ul>' + ''.join(
            f'<li>{_escape(d.get("text", ""))}: {_escape(d.get("reason", ""))}</li>' for d in checks["dropped"]) + '</ul>')
    parts.append('</details>')
    claims = checks.get("claims", [])
    if claims:
        parts.append('<section><h2>Evidence for each statement</h2>')
        for claim in claims:
            parts.append(f'<details><summary>{_escape(claim.get("text", ""))}</summary>')
            parts.append(f'<p>Status: {_escape(claim.get("status", "unchecked"))}. Model support is not independent verification.</p>')
            evidence = claim.get("sources", [])
            if not evidence:
                parts.append('<p>No claim-level source evidence was recorded.</p>')
            for source in evidence:
                parts.append('<blockquote>' + _escape(source.get("quote", "")) + '</blockquote><ul>' +
                             _source_link({**source, "title": "Read the source"}, sources) + '</ul>')
            parts.append('</details>')
        parts.append('</section>')
    else:
        parts.append('<p class="hint">Claim-level source evidence was not recorded for this edition.</p>')
    articles = _snapshot_articles(snapshot, story)
    parts.append('<section><h2>Original reporting and records</h2>' + _shared_owners(articles, sources) + '<ul>' + ''.join(
        _source_link(a, sources, owners=True) for a in articles) + '</ul></section>')
    parts.append('<p class="hint">Coverage describes the feeds monitored for this edition, not everything an outlet published. Labels reflect that edition’s source list.</p>')
    down = snapshot.get("feeds_down", [])
    if down:
        parts.append('<p>Feeds unavailable: ' + _escape(', '.join(sources.get(s, {}).get('name', s) for s in down)) + '.</p>')
    parts.append(f'<p><a href="/archive/{_escape(date)}.json">Download this edition’s evidence</a></p>')
    return ''.join(parts)


def render_archived_story(snapshot: dict, story: dict, base_url: str) -> str:
    return _document(story["headline"], ' '.join(story.get("bullets", []))[:240],
                     story_path(snapshot["edition"], story["id"]), _story_body(snapshot, story), base_url)


def _other_days(date: str, days: list[str]) -> str:
    """Links to the published days on either side of this one. Days with no edition are passed over."""
    before, after = max((d for d in days if d < date), default=None), min((d for d in days if d > date), default=None)
    links = [f'<a rel="{rel}" href="/editions/{_escape(d)}/">{label}: {long_date(d)}</a>'
             for d, rel, label in ((before, "prev", "Previous edition"), (after, "next", "Next edition")) if d]
    return f'<div class="other-days">{"".join(links)}</div>' if links else ""


def render_archived_edition(snapshot: dict, base_url: str, days: list[str] = ()) -> str:
    """`days` are all the published dates, so the page can link to its neighbors."""
    date = snapshot["edition"]
    other_days = _other_days(date, days)
    nav = f'<nav aria-label="Other editions">{other_days}</nav>' if other_days else ""
    stories, sources = snapshot.get("stories", []), snapshot.get("sources", {})
    # How each summary was made. Said once when it's the usual way, and on the story when it isn't.
    made = [_provenance(s) + "." + _borrowed_headline(s, sources) for s in stories]
    usual = "AI-generated summary."
    body = f'<h1>Edition of {long_date(date)}</h1>{updated_line(snapshot.get("updated_at"))}{nav}<p>The published edition, before reader settings. Source labels reflect the saved edition where available.{" Summaries are AI-generated." if usual in made else ""}</p>'
    if snapshot.get("sample") or any(s.get("written_by") == "mock" for s in stories):
        body = '<p class="note">Sample edition. These stories and outlets are invented.</p>' + body
    body += '<div class="edition-stories">'
    for story, how in zip(stories, made, strict=True):
        heading = _escape(story["headline"])
        if story.get("id") is not None:
            heading = f'<a href="{story_path(date, story["id"])}">{heading}</a>'
        body += f'<article><h2>{heading}</h2>'
        if how != usual and story.get("written_by") != "mock":  # the note at the top covers samples
            body += f'<p class="hint">{_escape(how)}</p>'
        body += '<ul class="bullets">' + ''.join(f'<li>{_escape(b)}</li>' for b in story.get("bullets", [])) + '</ul></article>'
    body += '</div>'
    if not stories:
        body += '<p>No stories were published in this edition.</p>'
    else:
        body += other_days  # again at the end, where a reader finishes
    return _document(f"Edition of {long_date(date)}", "The complete daily edition and its original sources.",
                     f"/editions/{date}/", body, base_url, wide=True)


def _month(days: list[Date]) -> str:
    """One month as a calendar, with a link on each day that has an edition. The
    reader page draws the same grid in renderDays()."""
    first, published = days[0], {d.day: d for d in days}

    def cell(n: int) -> str:
        if n not in published:
            return f"<td>{n or ''}</td>"
        d = published[n]
        return f'<td><a href="/editions/{d}/" aria-label="{long_date(str(d))}">{n}</a></td>'

    heads = "".join(f'<th scope="col" abbr="{d}">{d[:2]}</th>' for d in
                    ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"))
    weeks = "".join(f"<tr>{''.join(map(cell, week))}</tr>"
                    for week in Calendar(firstweekday=6).monthdayscalendar(first.year, first.month))
    return f"<table class=\"month\"><caption>{first:%B}</caption><thead><tr>{heads}</tr></thead><tbody>{weeks}</tbody></table>"


# Shows one year at a time, from a menu. The address keeps the year, so Back and a shared
# link work. Without scripts there's no menu and every year is on the page, newest first.
YEAR_MENU = """<script>(function () {
  var pick = document.getElementById("year"), years = document.querySelectorAll(".year");
  function show() {
    pick.value = new URLSearchParams(location.search).get("year") || years[0].id;
    if (!pick.value) pick.value = years[0].id;  // not a year we have
    years.forEach(function (y) { y.hidden = y.id !== pick.value; y.querySelector("h2").className = "sr-only"; });
  }
  pick.addEventListener("change", function () { history.pushState(null, "", "?year=" + pick.value); show(); });
  addEventListener("popstate", show);
  show();
  pick.parentNode.hidden = false;
})();</script>"""


def render_archive_index(dates: list[str], base_url: str, sample: bool = False) -> str:
    """Every edition on calendars, a year at a time, each year in calendar order."""
    days = [Date.fromisoformat(d) for d in sorted(dates)]
    body = "<h1>Past editions</h1>"
    if days:
        body += f"<p>Shaded days have an edition. The first was {long_date(str(days[0]))}.</p>"
    years = [(year, list(group)) for year, group in groupby(days, key=lambda d: d.year)]
    if len(years) > 1:
        options = "".join(f"<option>{year}</option>" for year, _ in reversed(years))
        body += f'<p class="pick-year" hidden><label for="year">Year</label><select id="year" autocomplete="off">{options}</select></p>'
    for year, group in reversed(years):
        months = "".join(_month(list(m)) for _, m in groupby(group, key=lambda d: d.month))
        body += f'<section class="year" id="{year}"><h2>{year}</h2><div class="months">{months}</div></section>'
    if len(years) > 1:
        body += YEAR_MENU
    if sample:
        body = '<p class="note">Sample archive. Stories and outlets are invented.</p>' + body
    return _document("Past editions", "Browse the complete Standard Edition archive.", "/editions/", body, base_url, wide=True)
