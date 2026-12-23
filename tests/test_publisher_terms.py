"""What publishers ask of us: robots.txt is obeyed, and an outlet's feed summary is
read but never published, without changing what later runs find."""

import http.client
import inspect
import io
import json
import threading
import time
import urllib.error
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from standardedition import archive, config, pipeline, robots
from standardedition.db import Article, connect, fill_summaries, load_extra, upsert_articles
from standardedition.edition import Edition, _find_reposts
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
    ("User-agent: *\nDisallow: /a*b*c", "/a-c-b", True),
    ("User-agent: *\nDisallow: /a*a$", "/a", True),                        # the two ends can't overlap
    ("User-agent: *\nDisallow: /feed$", "/feeds", True),
    ("User-agent: *\nDisallow: /f%65ed", "/feed", False),                  # one address, two spellings
    ("User-agent: *\nDisallow: /a%2fb", "/a%2Fb", False),
    ("User-agent: *\nDisallow: /a%2Fb", "/a/b", True),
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


@pytest.mark.parametrize("reply, allowed", [(404, True), (403, True), (503, False), (TimeoutError(), False),
                                            (http.client.BadStatusLine("?"), False)])
def test_a_missing_file_allows_the_feed_and_an_unreachable_one_does_not(monkeypatch, reply, allowed):
    answers(monkeypatch, lambda url: reply)
    if allowed:
        Robots("bot").check("https://x.test/feed")
    else:
        with pytest.raises(PermissionError, match="couldn't read"):
            Robots("bot").check("https://x.test/feed")


def feed(sid, url):
    return Source(id=sid, name=sid, url=url, lean="center", type="national", fetcher="rss")


@pytest.fixture
def site():
    """Starts small local sites, and records every path each is asked for."""
    servers = []

    def start(pages):
        asked = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(self.path)
                status, body = pages.get(self.path, (404, ""))
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", body)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}", asked

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


BARRED = (200, "User-agent: *\nDisallow: /")
RSS = (200, '<rss version="2.0"><channel><item><title>T</title><link>https://x.test/1</link></item></channel></rss>')


def test_a_feed_that_bars_bots_is_a_reported_problem_and_is_never_read(site):
    url, asked = site({"/robots.txt": BARRED, "/a": RSS, "/b": RSS})
    articles, health = fetch_all({s.id: s for s in [feed("a", url + "/a"), feed("b", url + "/b")]})
    assert articles == [] and all(not h.ok and "asks bots not to read" in h.error for h in health)
    assert asked == ["/robots.txt"]  # once for both feeds


def test_an_allowed_feed_is_read(site):
    url, asked = site({"/a": RSS})
    articles, health = fetch_all({"a": feed("a", url + "/a")})
    assert [a.title for a in articles] == ["T"] and health[0].ok and asked == ["/robots.txt", "/a"]


def test_sections_share_one_outlet_and_deduplicate_links(site):
    other = (200, RSS[1].replace("x.test/1", "x.test/2"))
    url, asked = site({"/a": RSS, "/b": RSS, "/c": other})
    outlet = replace(feed("a", url + "/a"), params={"extra_feeds": [url + "/b", url + "/c"]})
    articles, health = fetch_all({"a": outlet})
    assert [(a.source_id, a.url) for a in articles] == [("a", "https://x.test/1"), ("a", "https://x.test/2")]
    assert len(health) == 1 and health[0].ok and health[0].items == 2
    assert asked == ["/robots.txt", "/a", "/b", "/c"]


@pytest.mark.parametrize("first, second", [("/blocked", "/news"), ("/news", "/blocked")])
def test_a_blocked_section_is_reported_and_the_other_still_works(site, first, second):
    url, asked = site({"/robots.txt": (200, "User-agent: *\nDisallow: /blocked"), "/news": RSS})
    outlet = replace(feed("a", url + first), params={"extra_feeds": [url + second]})
    articles, health = fetch_all({"a": outlet})
    assert asked == ["/robots.txt", "/news"]
    assert len(articles) == 1 and health[0].ok
    assert "/blocked" in health[0].error


def test_an_outlet_is_down_when_all_sections_fail(site):
    url, asked = site({"/robots.txt": BARRED})
    outlet = replace(feed("a", url + "/a"), params={"extra_feeds": [url + "/b"]})
    articles, health = fetch_all({"a": outlet})
    assert not articles and len(health) == 1 and not health[0].ok
    assert asked == ["/robots.txt"]


def test_a_redirected_feed_is_checked_before_it_is_read_there(site):
    barred, asked = site({"/robots.txt": BARRED, "/feed": RSS})
    url, _ = site({"/a": (302, barred + "/feed")})
    articles, health = fetch_all({"a": feed("a", url + "/a")})
    assert articles == [] and "asks bots not to read" in health[0].error and asked == ["/robots.txt"]


def test_robots_patterns_with_many_wildcards_are_quick():
    rules = rules_for("User-agent: *\nDisallow: /" + "*/" * 12 + "x$")
    started = time.perf_counter()
    assert permits(rules, "https://x.test" + "/a" * 500)
    assert time.perf_counter() - started < 1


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
        assert not {"SP500", "DJIA", "NASDAQCOM"} & {m["id"] for m in data["markets"]}, path.name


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


# ---- Second runs, with stories made for each case ----

OUTLETS = [s.id for s in SOURCES.values() if s.type != "primary"]
WIRE = ("The Senate voted 62 to 38 on Tuesday to approve a short-term funding bill that keeps federal agencies "
        "open through January, sending the measure to the House for a vote later this week.")


def report(outlet, title, summary, hour):
    return Article(OUTLETS[outlet], f"https://{OUTLETS[outlet]}.test/{hour}", title, summary, f"2026-11-04T{hour:02}:00:00+00:00")


class Reports(FixtureInputs):
    def __init__(self, *reports):
        super().__init__(SOURCES)
        self.reports = reports

    def articles(self, since=None):
        return [replace(a) for a in self.reports], []


def two_runs(tmp_path, first, second, keep=True):
    """A morning run, then one from a database restored from its edition file."""
    kept = tmp_path / "feed-text.json"
    morning = run(Reports(*first), None, tmp_path / "t.db", DATE, tmp_path / "archive", feed_text=kept)
    if not keep:
        kept.unlink()
    db = restored(tmp_path, "later.db")
    recovered = Edition.load(connect(db), SOURCES, DATE)
    return morning, recovered, run(Reports(*second), None, db, DATE, tmp_path / "archive", feed_text=kept)


def copies(e):
    """{outlet: the outlet it repeats} for an edition's articles."""
    return {a["source_id"]: a["copy_of"] for s in e.page_data("https://x.test")["stories"] for a in s["articles"]}


def test_an_outlet_that_edits_its_feed_text_stays_in_the_story(tmp_path):
    first = [report(0, "Senate passes short-term funding bill", WIRE, 8), report(1, "Vote in Washington averts a shutdown", WIRE, 9),
             report(2, "Senate sends funding bill to the House", WIRE, 10)]
    edited = replace(first[1], summary="Weather closures, traffic advisories, school sports scores and a look at weekend events.")
    morning, _, evening = two_runs(tmp_path, first, [first[0], edited, first[2]])
    assert stories(morning) == stories(evening) and [s.headline for s in morning.stories] == [s.headline for s in evening.stories]


SHARED = "Shutdown averted as Senate approves funding bill through January"
LONG = "Senate approves short-term funding bill to keep federal agencies open through January after weeks of "


@pytest.mark.parametrize("reports, marks, keep", [
    # Two copies share a headline, but both repeat the first outlet's report.
    ([report(0, "Senate passes short-term funding bill to keep government open", WIRE, 8), report(1, SHARED, WIRE, 9),
      report(2, SHARED, WIRE, 10)], {0: None, 1: 0, 2: 0}, True),
    # Like headlines over separate reports. The later run has lost the kept text.
    ([report(0, LONG + "talks", "Lawmakers from both parties backed the measure, and House leaders said they would take it up "
                                "on Thursday morning before the deadline.", 8),
      report(1, LONG + "debate", "Our correspondent spoke with park rangers, airport screeners and contract cleaners who had "
                                 "been preparing to miss a second paycheck.", 9)], {0: None, 1: None}, False),
])
def test_repeated_reports_stay_as_published(tmp_path, reports, marks, keep):
    expected = {OUTLETS[a]: None if b is None else OUTLETS[b] for a, b in marks.items()}
    for e in two_runs(tmp_path, reports, [], keep):
        assert copies(e) == expected


def test_a_report_that_joins_later_is_marked_without_judging_the_others_again(tmp_path):
    first = [report(0, LONG + "talks", "Lawmakers from both parties backed the measure, and House leaders said they would take it up.", 8),
             report(1, LONG + "debate", "Our correspondent spoke with park rangers, airport screeners and contract cleaners.", 9)]
    late = report(2, LONG + "talks", "", 11)
    _, _, evening = two_runs(tmp_path, first, [late], keep=False)
    assert copies(evening) == {OUTLETS[0]: None, OUTLETS[1]: None, OUTLETS[2]: OUTLETS[0]}


def test_a_mark_goes_when_its_original_leaves_the_story():
    a, b, c = (report(0, SHARED, WIRE, 8), report(1, SHARED, "", 9), report(2, "Another headline about the vote", "", 10))
    story = pipeline.Story(DATE, "H", ["B."], None, "government", "us", "mock", [b, c], id=1)
    found = _find_reposts([story], {1: {a.url, b.url, c.url}}, {"1": {b.url: a.url, c.url: b.url}})
    assert found == {"1": {c.url: b.url}}


def test_marks_stand_while_a_storys_articles_are_the_same():
    a, b = report(0, "Senate passes funding bill", WIRE, 8), report(1, "Shutdown averted in Washington", "Edited since.", 9)
    story = pipeline.Story(DATE, "H", ["B."], None, "government", "us", "mock", [a, b], id=1)
    assert _find_reposts([story], {1: {a.url, b.url}}, {"1": {b.url: a.url}}) == {"1": {b.url: a.url}}


def test_a_bigger_new_story_does_not_take_an_earlier_storys_id(tmp_path):
    quake = "A magnitude 6 earthquake struck the northern coast overnight, damaging bridges and closing two airports."
    cut = "The central bank cut its benchmark interest rate by a quarter point, citing slower hiring and cooling prices."
    first = [report(0, "Senate approves funding bill", WIRE, 8), report(1, "Senate approves short-term funding bill", WIRE, 9),
             report(2, "Funding bill approved by Senate", WIRE, 9), report(3, "Earthquake damages bridges on northern coast", quake, 8),
             report(4, "Earthquake on northern coast closes airports", quake, 9), report(0, "Northern coast earthquake damages bridges", quake, 10)]
    new = [report(i, "Central bank cuts interest rate by quarter point", cut, 11 + i) for i in range(5)]
    morning, _, evening = two_runs(tmp_path, first, first + new)
    before, after = stories(morning), stories(evening)
    assert len(after) == len(before) + 1 and {i: after[i] for i in before} == before


def test_stored_text_is_filled_in_but_never_replaced(tmp_path):
    conn = connect(tmp_path / "t.db")
    full, blank = report(0, "One", "First text.", 8), report(1, "Two", "", 9)
    assert upsert_articles(conn, [full, blank]) == 2
    assert upsert_articles(conn, [replace(full, summary="Edited.")]) == 0
    fill_summaries(conn, {full.url: "Kept.", blank.url: "Kept."})
    assert dict(conn.execute("SELECT title, summary FROM articles").fetchall()) == {"One": "First text.", "Two": "Kept."}


@pytest.mark.parametrize("args, expected", [([], config.FEED_TEXT_PATH), (["--fixtures", "--mock-llm"], None)])
def test_only_live_runs_keep_feed_text(monkeypatch, args, expected):
    seen = {}
    monkeypatch.setattr(pipeline, "run", lambda *a, **k: seen.update(inspect.signature(run).bind(*a, **k).arguments))
    pipeline.main(["run", "--no-archive", *args])
    assert seen.get("feed_text") == expected
