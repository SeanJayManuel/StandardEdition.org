"""What publishers ask of us: robots.txt is obeyed, and an outlet's feed summary is
read but never published, without changing what later runs find."""

import io
import json
import urllib.error

import pytest

from standardedition import archive, config, ingest, markets, robots
from standardedition.db import connect, load_extra
from standardedition.edition import Edition
from standardedition.ingest import fetch_all
from standardedition.inputs import FixtureInputs
from standardedition.pipeline import run
from standardedition.robots import Robots, permits, rules_for
from standardedition.sources import Source, load_sources

SOURCES = load_sources(config.FIXTURE_SOURCES_PATH)
DATE = "2026-11-04"
OFFICIAL = {s.id for s in SOURCES.values() if s.type == "primary"}


# ---- robots.txt ----

@pytest.mark.parametrize("text, path, allowed", [
    ("User-agent: *\nDisallow: /", "/feed", False),
    ("User-agent: *\nDisallow:", "/feed", True),
    ("", "/feed", True),
    ("User-agent: *\nDisallow: /\nAllow: /feed", "/feed.xml", True),      # the longest match wins
    ("User-agent: *\nAllow: /\nDisallow: /feed", "/feed.xml", False),
    ("User-agent: *\nDisallow: /feed\nAllow: /feed", "/feed", True),       # Allow wins a tie
    ("User-agent: *\nDisallow: /*.xml$", "/a/feed.xml", False),
    ("User-agent: *\nDisallow: /*.xml$", "/a/feed.xml?x=1", True),
    ("User-agent: *\nDisallow: /*?", "/feed?format=rss", False),
    ("User-agent: OtherBot\nDisallow: /", "/feed", True),
    ("User-agent: OtherBot\nUser-agent: *\nDisallow: /", "/feed", False),  # one group, two names
    ("User-agent: *\nDisallow: /\n\nUser-agent: StandardEditionBot\nDisallow: /private", "/feed", True),  # our own group
    ("User-agent: StandardEditionBot # us\nDisallow: / # all\n\nUser-agent: *\nAllow: /", "/feed", False),
])
def test_robots_rules(text, path, allowed):
    assert permits(rules_for(text), "https://x.test" + path) is allowed


def answers(monkeypatch, reply):
    """Serve `reply(url)` as every robots.txt, and list the addresses asked for."""
    asked = []

    def urlopen(request, timeout=None):
        asked.append(request.full_url)
        result = reply(request.full_url)
        if isinstance(result, int):
            raise urllib.error.HTTPError(request.full_url, result, "", {}, None)
        if isinstance(result, Exception):
            raise result
        return io.BytesIO(result.encode())

    monkeypatch.setattr(robots.urllib.request, "urlopen", urlopen)
    return asked


@pytest.mark.parametrize("reply, allowed", [(404, True), (403, True), (503, False), (TimeoutError(), False)])
def test_a_missing_file_allows_the_feed_and_an_unreachable_one_does_not(monkeypatch, reply, allowed):
    answers(monkeypatch, lambda url: reply)
    if allowed:
        Robots("bot").check("https://x.test/feed")
    else:
        with pytest.raises(PermissionError, match="couldn't read"):
            Robots("bot").check("https://x.test/feed")


def feed(sid, url):
    return Source(id=sid, name=sid, url=url, lean="center", type="national", fetcher="rss")


def test_a_feed_that_bars_bots_is_a_reported_problem_and_is_never_read(monkeypatch):
    asked = answers(monkeypatch, lambda url: "User-agent: *\nDisallow: /")
    monkeypatch.setattr(ingest.feedparser, "parse", lambda *a, **k: pytest.fail("the feed was read"))
    sources = {s.id: s for s in [feed("a", "https://x.test/a"), feed("b", "https://x.test/b")]}
    articles, health = fetch_all(sources)
    assert articles == [] and all(not h.ok and "asks bots not to read" in h.error for h in health)
    assert asked == ["https://x.test/robots.txt"]  # once for both feeds


def test_a_redirected_feed_is_checked_where_it_lands(monkeypatch):
    answers(monkeypatch, lambda url: "User-agent: *\nDisallow: /" if "moved" in url else "")
    real = ingest.feedparser.parse("<rss><channel><item><title>T</title><link>https://x.test/1</link></item></channel></rss>")
    real["href"] = "https://moved.test/feed"
    monkeypatch.setattr(ingest.feedparser, "parse", lambda *a, **k: real)
    articles, health = fetch_all({"a": feed("a", "https://x.test/a")})
    assert articles == [] and "moved.test" in health[0].error


# ---- Outlets' feed summaries ----

def summaries(data):
    """{is it official: the summaries present} for an edition file."""
    out = {True: set(), False: set()}
    for a in data["articles"]:
        out[a["source_id"] in OFFICIAL].add(a["summary"])
    return out


def test_an_edition_file_has_official_summaries_and_no_outlet_ones(tmp_path):
    run(FixtureInputs(SOURCES), None, tmp_path / "t.db", DATE, tmp_path / "archive")
    data = json.loads((tmp_path / "archive" / f"{DATE}.json").read_text())
    found = summaries(data)
    assert found[False] == {""} and all(found[True])


def test_every_archived_edition_in_the_repo_is_clean():
    for path in config.ARCHIVE_DIR.glob("20*.json"):
        data = json.loads(path.read_text())
        official = {sid for sid, s in data["sources"].items() if s["type"] == "primary"}
        assert not [a["url"] for a in data["articles"] if a["summary"] and a["source_id"] not in official], path.name
        assert {m["id"] for m in data["markets"]} <= {s["id"] for s in markets.load_series()}, path.name


class Emptied(FixtureInputs):
    """Every feed has moved on, so a later run has only what was kept."""

    def articles(self, since=None):
        return [], super().articles(since)[1]


def restored(tmp_path, name):
    """A new database from the edition files, as each scheduled run starts."""
    db = tmp_path / name
    archive.main(["restore", "--db", str(db), "--from", str(tmp_path / "archive")])
    return db


def stories(e):
    return {s.id: sorted(a.url for a in s.articles) for s in e.stories}


def test_a_later_run_groups_the_same_with_the_kept_text(tmp_path):
    kept = tmp_path / "feed-text.json"
    first = run(FixtureInputs(SOURCES), None, tmp_path / "t.db", DATE, tmp_path / "archive", feed_text=kept)
    db = restored(tmp_path, "later.db")
    assert connect(db).execute("SELECT COUNT(*) FROM articles WHERE summary != '' AND source_id NOT IN "
                               f"({','.join('?' * len(OFFICIAL))})", sorted(OFFICIAL)).fetchone()[0] == 0
    second = run(Emptied(SOURCES), None, db, DATE, tmp_path / "archive", feed_text=kept)
    assert stories(first) == stories(second) and first.reposts == second.reposts
    assert any(a.summary for s in second.stories for a in s.articles if a.source_id not in OFFICIAL)


def test_a_fresh_fetch_also_gives_restored_articles_their_text(tmp_path):
    run(FixtureInputs(SOURCES), None, tmp_path / "t.db", DATE, tmp_path / "archive")
    again = run(FixtureInputs(SOURCES), None, restored(tmp_path, "later.db"), DATE)
    assert all(a.summary for s in again.stories for a in s.articles)


def test_repeated_reports_survive_a_restore_without_the_text(tmp_path):
    first = run(FixtureInputs(SOURCES), None, tmp_path / "t.db", DATE, tmp_path / "archive")
    assert any(first.reposts.values())  # the sample has a repeated report
    conn = connect(restored(tmp_path, "later.db"))
    assert load_extra(conn, DATE, "reposts") == first.reposts
    assert Edition.load(conn, SOURCES, DATE).page_data("https://x.test")["stories"] == first.page_data("https://x.test")["stories"]


def test_the_kept_text_is_only_this_windows_outlet_text(tmp_path):
    kept = tmp_path / "feed-text.json"
    kept.write_text(json.dumps({"https://old.test/1": "Last week's text."}))
    e = run(FixtureInputs(SOURCES), None, tmp_path / "t.db", DATE, tmp_path / "archive", feed_text=kept)
    urls = set(json.loads(kept.read_text()))
    official = {a["url"] for a in json.loads((tmp_path / "archive" / f"{DATE}.json").read_text())["articles"]
                if a["source_id"] in OFFICIAL}
    assert "https://old.test/1" not in urls and not urls & official
    assert {a.url for s in e.stories for a in s.articles if a.source_id not in OFFICIAL} <= urls


def test_a_damaged_kept_file_is_ignored(tmp_path):
    kept = tmp_path / "feed-text.json"
    kept.write_text("{")
    assert run(FixtureInputs(SOURCES), None, tmp_path / "t.db", DATE, feed_text=kept).stories
    assert json.loads(kept.read_text())
