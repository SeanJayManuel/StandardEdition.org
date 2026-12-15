"""Stories only one side ran: written up, listed apart, and described only as far
as the day's reading supports."""

import json
import subprocess
import xml.etree.ElementTree as ET

import pytest

from standardedition import config, db, research, rubric
from standardedition.edition import Edition, restore
from standardedition.reader import feeds
from standardedition.render import render_page
from standardedition.sources import load_sources

from .core import select

SOURCES = load_sources(config.ROOT / "fixtures" / "parity_sources.yaml")


def score(*ids):
    return rubric.score(SOURCES[i] for i in ids)


def data(*groups, feeds_down=()):
    d = Edition("2026-11-04", [], SOURCES, [], list(feeds_down)).page_data("https://example.org")
    d["stories"] = [
        {"id": i, "headline": f"Story {i}", "bullets": ["A fact."], "whats_next": "", "topic": "government", "checks": {},
         "day": 1, "articles": [{"source_id": s, "title": "T", "url": f"https://x.test/{i}/{s}"} for s in g]}
        for i, g in enumerate(groups, 1)
    ]
    return d


@pytest.mark.parametrize("ids", [("l2", "l3"), ("c1", "c2"), ("r1", "r2")])
def test_two_outlets_on_any_side_are_a_blind_spot(ids):
    sc = score(*ids)
    assert rubric.lane(sc, "strict") == "blindspot" and rubric.is_candidate(sc)


def test_one_outlet_with_an_unrated_one_is_not():
    assert rubric.lane(score("l2", "u1"), "strict") is None


def test_unrated_outlets_dont_hide_a_blind_spot():
    assert rubric.lane(score("l2", "l3", "u1"), "strict") == "blindspot"


def test_two_sides_are_not_a_blind_spot():
    assert not rubric.is_blindspot(score("l2", "r2"))


def test_a_story_above_the_threshold_stays_in_the_main_list():
    assert rubric.lane(score("l1", "l2", "l3", "l4"), "broad") == "main"


def test_it_can_be_turned_off():
    assert rubric.lane(score("l2", "l3"), "strict", blindspots=False) is None


def test_a_blind_spot_outranks_the_government_lane():
    assert rubric.lane(score("l2", "l3", "st"), "strict", official=False) == "blindspot"


def test_never_in_the_spotlight():
    res = select(data(("l2", "l3"), ("l1", "c1", "r1")), "spotlight=1&threshold=strict")
    assert [x["lane"] for x in res["items"]] == ["main"]


def test_says_what_was_read():
    res = select(data(("r1", "r2")), "threshold=strict")
    assert res["items"][0]["lane"] == "blindspot"
    assert res["items"][0]["why"].startswith("Among the outlets we read, only right outlets ran this.")
    assert "One side only: Story 1" in res["rss"] and "Government" not in res["rss"].split("<item>")[1].split("</title>")[0]


def test_leaving_out_a_source_changes_the_words():
    res = select(data(("r1", "r2")), "threshold=strict&exclude=l1")
    assert res["items"][0]["why"].startswith("Among the outlets you kept, only right outlets ran this.")


def test_no_claim_when_a_missing_sides_feed_failed():
    res = select(data(("r1", "r2"), feeds_down=["l1"]), "threshold=strict")
    assert "We couldn't read L1 today" in res["items"][0]["why"] and "only right" not in res["items"][0]["why"]
    assert "Coverage unclear: Story 1" in res["rss"]


def test_a_failed_feed_on_the_same_side_changes_nothing():
    res = select(data(("r1", "r2"), feeds_down=["r3"]), "threshold=strict")
    assert res["items"][0]["why"].startswith("Among the outlets we read")


def test_a_reader_who_turned_it_off_sees_why():
    res = select(data(("r1", "r2")), "threshold=strict&blindspots=0")
    assert res["items"] == [] and res["filtered"][0]["reason"] == "blindspot"


def test_failed_feeds_survive_a_rebuild_from_edition_files(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    edition = Edition("2026-11-04", [], SOURCES, [], ["l1"])
    edition.save(conn)
    edition.write_file(tmp_path / "archive", [], [], "none")
    restore(tmp_path / "archive", tmp_path / "b.db")
    assert db.load_extra(db.connect(tmp_path / "b.db"), "2026-11-04", "feeds_down") == ["l1"]


# ---------- the blind-spot page and its feed

JSDOM = pytest.mark.skipif(not (config.ROOT / "node_modules" / "jsdom").exists(), reason="needs `npm install`")


def outlet(name, lean):
    return {"name": name, "lean": lean, "type": "national", "role": None, "weight": 1.0, "ratings": {}}


THEN = {"a": outlet("Alder Post", "left"), "b": outlet("Birch Times", "left"),
        "c": outlet("Cedar Wire", "center"), "d": outlet("Dogwood Daily", "right"), "e": outlet("Elm Gazette", "right")}


def story(date, i, *outlets):
    return {"key": f"{date}-{i}", "id": i, "date": date, "headline": f"Story {i}", "bullets": ["A fact."], "topic": "economy",
            "day": 1, "whats_next": "", "checks": {}, "sides": {}, "thread_id": None, "written_by": "mock",
            "articles": [{"source_id": o, "title": "T", "url": f"https://x.test/{i}/{o}", "published_at": f"{date}T12:00:00+00:00"}
                         for o in outlets]}


def day(feeds_down=(), known=True, sources=THEN):
    return {"sources": sources, "feeds_down": list(feeds_down), "coverage_known": known}


def past_days(stories, editions):
    """What web/core.js makes of a research index, with `SOURCES` as today's list."""
    index = {"days": sorted(editions, reverse=True), "stories": stories, "records": [], "editions": editions}
    script = """
const {index, data} = JSON.parse(require("fs").readFileSync(0, "utf8"));
require("./web/core.js");
const days = EditionCore.research.blindspotDays(index, data);
console.log(JSON.stringify(days.map(d => ({date: d.date, known: d.known, unread: d.unread,
  found: d.found.map(x => [x.story.id, x.score.leans[0], x.words]), unclear: d.unclear.map(x => x.story.id)}))));"""
    out = subprocess.run(["node", "-e", script], cwd=config.ROOT, input=json.dumps({"index": index, "data": data()}),
                         capture_output=True, text=True, check=True)
    return {d["date"]: d for d in json.loads(out.stdout)}


def test_past_days_follow_the_rule_for_every_side():
    d = "2026-11-03"
    sources = {**THEN, "c2": outlet("Cypress Wire", "center"), "u": outlet("Umber Review", "unrated")}
    got = past_days([story(d, 1, "a", "b"), story(d, 2, "c", "c2"), story(d, 3, "d", "e", "u"), story(d, 4, "a"),
                     story(d, 5, "a", "u"), story(d, 6, "a", "d")], {d: day(sources=sources)})[d]
    assert sorted(x[:2] for x in got["found"]) == [[1, "left"], [2, "center"], [3, "right"]]
    assert all(words == f"Among the outlets we read, only {side} outlets ran this." for _, side, words in got["found"])


def test_a_past_day_uses_its_own_labels_and_not_todays():
    """Today's list doesn't know these outlets at all, and one was relabeled between the two days."""
    moved = {**THEN, "b": outlet("Birch Times", "center")}
    got = past_days([story("2026-11-02", 1, "a", "b"), story("2026-11-03", 2, "a", "b")],
                    {"2026-11-02": day(), "2026-11-03": day(sources=moved)})
    assert [x[0] for x in got["2026-11-02"]["found"]] == [1] and got["2026-11-03"]["found"] == []


def test_a_failed_feed_on_a_missing_side_withholds_only_that_claim():
    d, other = "2026-11-03", "2026-11-02"
    got = past_days([story(d, 1, "a", "b"), story(d, 2, "d", "e"), story(other, 3, "a", "b")],
                    {d: day(feeds_down=["d"]), other: day()})
    assert [x[0] for x in got[d]["found"]] == [2] and got[d]["unclear"] == [1] and got[d]["unread"] == ["Dogwood Daily"]
    assert [x[0] for x in got[other]["found"]] == [3]  # one day's failure says nothing about another's


def test_unknown_source_status_claims_nothing():
    d, gone = "2026-11-03", "2026-11-02"
    got = past_days([story(d, 1, "a", "b"), story(gone, 2, "a", "b")], {d: day(known=False), gone: None})
    assert all(got[x] == {"date": x, "known": False, "unread": [], "found": [], "unclear": []} for x in (d, gone))


def test_an_old_edition_file_without_failed_feeds_is_unknown(tmp_path):
    """Files from before `feeds_down` must not come back as "every feed was read"."""
    Edition("2026-11-03", [], SOURCES).save(db.connect(tmp_path / "a.db"))
    path = Edition("2026-11-03", [], SOURCES).write_file(tmp_path / "archive", [], [], "none")
    for name, known in (("new", True), ("old", False)):
        raw = json.loads(path.read_text())
        if not known:
            del raw["feeds_down"]
        path.write_text(json.dumps(raw))
        restore(tmp_path / "archive", tmp_path / "used.db")  # over what the last file left there
        conn = db.connect(tmp_path / "used.db")
        context = research.build(conn, SOURCES)["editions"]["2026-11-03"]
        assert context["coverage_known"] is known and context["feeds_down"] == [] and "l1" in context["sources"]
        assert Edition.load(conn, SOURCES).coverage_known is known


def feed(d):
    return ET.fromstring(feeds(d, [], blindspots=True)[0]).find("channel")


def test_feed_lists_blind_spots_as_the_main_feed_does():
    d = data(("l2", "l3"), ("l1", "c1", "r1"), ("r1", "r2"), ("l1", "l2", "l3", "l4"))
    main = {i.findtext("guid"): i for i in ET.fromstring(feeds(d, ["threshold=strict"])[0]).iter("item")}
    items = feed(d).findall("item")
    assert {i.findtext("guid") for i in items} == {f"standardedition-2026-11-04-{n}" for n in (1, 3, 4)}
    for item in items:
        assert ET.tostring(item) == ET.tostring(main[item.findtext("guid")])
        assert item.findtext("link").startswith("https://example.org/editions/2026-11-04/stories/")


def test_feed_has_a_fixed_address_and_says_what_it_is():
    channel = feed(data(("l2", "l3")))
    assert channel.find("{http://www.w3.org/2005/Atom}link").get("href") == "https://example.org/feeds/blind-spots.xml"
    assert channel.findtext("title") == "The Standard Edition: Blind spots"
    assert "among the outlets we read" in channel.findtext("description")


def test_feed_claims_nothing_it_couldnt_check():
    assert [i.findtext("title") for i in feed(data(("r1", "r2"), ("l2", "l3"), feeds_down=["l1"])).findall("item")] == \
        ["One side only: Story 2"]
    unknown = {**data(("r1", "r2")), "coverage_known": False}
    assert feed(unknown).findall("item") == [] and feed(data()).findall("item") == []


def test_local_preview_serves_the_feed(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from standardedition import web
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "a.db")
    Edition("2026-11-04", [], SOURCES).save(db.connect(tmp_path / "a.db"))
    res = TestClient(web.app).get("/feeds/blind-spots.xml")
    assert res.status_code == 200 and res.headers["content-type"].startswith("application/rss+xml")


PAGE_RUNNER = r"""
const { JSDOM } = require("jsdom"), fs = require("fs");
const [html, index, mode, steps] = [fs.readFileSync(process.argv[1], "utf8"), process.argv[2], process.argv[3], JSON.parse(process.argv[4])];
let state = mode, fetched = 0, scrolled = 0;
const dom = new JSDOM(html, { url: "https://example.org/" + steps.shift(), runScripts: "dangerously", pretendToBeVisual: true, beforeParse(w) {
  w.scrollTo = () => { scrolled++; }; w.HTMLElement.prototype.scrollIntoView = () => {};
  w.fetch = () => { fetched++; return state === "down" ? Promise.reject(new Error("offline"))
    : Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(index)) }); };
} });
const d = dom.window.document, wait = () => new Promise((r) => setTimeout(r, 30));
const see = () => ({ hash: dom.window.location.hash, hidden: d.getElementById("view-blind-spots").hidden, fetched, scrolled, title: d.title,
  status: d.getElementById("blind-status").textContent, focus: d.activeElement.textContent.trim(),
  sides: [...d.querySelectorAll("#blind-sides a")].map((a) => a.textContent.trim()),
  current: [...d.querySelectorAll("#blind-sides a[aria-current]")].map((a) => a.getAttribute("href")),
  days: [...d.querySelectorAll(".blind-day")].map((n) => ({ date: n.querySelector("h2").textContent,
    links: [...n.querySelectorAll(".headline a")].map((a) => a.getAttribute("href")),
    scales: [...n.querySelectorAll(".scale")].map((s) => s.getAttribute("aria-label")),
    counts: [...n.querySelectorAll(".scale-counts")].map((s) => [...s.children].map((c) => c.textContent).join(", ")),
    words: [...n.querySelectorAll(".quick li > div > span:last-child")].map((s) => s.textContent),
    notes: [...n.querySelectorAll("p")].map((p) => p.textContent) })) });
(async () => {
  const loading = see(); await wait(); const seen = [see()];
  for (const step of steps) {
    if (step === "back") dom.window.history.back();
    else if (step === "forward") dom.window.history.forward();
    else if (step === "online") state = "ok";
    else { scrolled = 0; const n = d.querySelector(step); n.focus(); n.click(); }
    await wait(); seen.push(see());
  }
  console.log(JSON.stringify({ loading, seen, feed: d.getElementById("blind-feed-url").value }));
  dom.window.close();
})();
"""


def band(page):
    """Today's list of stories only one side ran."""
    script = """
const { JSDOM } = require("jsdom");
const dom = new JSDOM(require("fs").readFileSync(process.argv[1], "utf8"), { url: "https://example.org/?threshold=strict",
  runScripts: "dangerously", pretendToBeVisual: true, beforeParse(w) { w.scrollTo = () => {}; } });
const box = dom.window.document.getElementById("one-side"), all = (q) => [...box.querySelectorAll(q)];
console.log(JSON.stringify({ words: box.textContent, links: all("a").map((a) => a.getAttribute("href")),
  scales: all(".scale").map((s) => s.getAttribute("aria-label")), counts: all(".scale-counts").map((s) => s.textContent) }));
dom.window.close();"""
    out = subprocess.run(["node", "-e", script, str(page)], cwd=config.ROOT, capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def open_blindspots(tmp_path, *steps, mode="ok", index=None):
    today, d3, d2, d1 = "2026-11-04", "2026-11-03", "2026-11-02", "2026-11-01"
    index = index or {"days": [today, d3, d2, d1], "records": [], "editions": {
        today: day(), d3: day(feeds_down=["d"]), d2: day(), d1: day(known=False)},
        "stories": [story(today, 9, "a", "b"), story(today, 8, "d", "e"), story(d3, 7, "a", "b"), story(d3, 6, "d", "e"),
                    story(d2, 5, "a", "c", "d"), story(d1, 4, "a", "b")]}
    page = tmp_path / "page.html"
    # One of today's feeds failed, and today's list knows none of these outlets: neither may change a past day.
    page.write_text(render_page({**data(feeds_down=["c1"]), "research_url": "research.json"}))
    out = subprocess.run(["node", "-e", PAGE_RUNNER, str(page), json.dumps(index), mode, json.dumps(list(steps))],
                         cwd=config.ROOT, capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@JSDOM
def test_page_groups_by_day_and_says_what_it_cant(tmp_path):
    res = open_blindspots(tmp_path, "#blind-spots")
    page = res["seen"][0]
    assert res["loading"]["status"] == "Loading past days…" and res["feed"] == "https://example.org/feeds/blind-spots.xml"
    assert page["title"] == "Blind spots | The Standard Edition"
    assert page["status"] == "3 blind spots listed, in the last 4 editions. We can't say for 1 edition."
    today, unread, none, unknown = page["days"]
    assert sorted(today["links"]) == ["#story-8", "#story-9"] and today["notes"] == ["2 stories"]
    assert unread["links"] == ["/editions/2026-11-03/stories/6/"]
    assert unread["notes"][1] == "We couldn't read Dogwood Daily that day, so we left out 1 story: we can't say whether other sides ran it."
    assert none["links"] == [] and none["notes"] == ["No blind spots this day."]
    assert unknown["links"] == [] and "can't say what only one side ran" in unknown["notes"][0]
    covered = {"left": "Left: 2, Center: 0, Right: 0", "right": "Left: 0, Center: 0, Right: 2"}
    for shown, sides in ((today, ["left", "right"]), (unread, ["right"])):
        others = {"left": "center and right", "right": "left and center"}
        assert sorted(shown["counts"]) == sorted(covered[s] for s in sides)
        assert sorted(shown["scales"]) == [f"Covered by {s}. No coverage found in our feeds from {others[s]}" for s in sides]
        assert sorted(shown["words"]) == [f"Among the outlets we read, only {s} outlets ran this." for s in sides]


@JSDOM
def test_a_left_out_story_names_only_the_feeds_it_lacked(tmp_path):
    d = "2026-11-03"
    index = {"days": [d], "records": [], "editions": {d: day(feeds_down=["a", "d"])}, "stories": [story(d, 1, "b", "a")]}
    assert open_blindspots(tmp_path, "#blind-spots", index=index)["seen"][0]["days"][0]["notes"] == [
        "We couldn't read Dogwood Daily that day, so we left out 1 story: we can't say whether other sides ran it."
        " We couldn't read Alder Post either, so other stories may be missing."]
    index["stories"] = []
    assert open_blindspots(tmp_path, "#blind-spots", index=index)["seen"][0]["days"][0]["notes"] == [
        "No blind spots this day.", "We couldn't read Alder Post or Dogwood Daily that day, so some stories may be missing here."]


@JSDOM
def test_the_footer_link_starts_the_page_again(tmp_path):
    """Choosing a side keeps the reader's place. A link elsewhere, such as the footer's, is a move to the page."""
    foot = '.foot-links a[href="#blind-spots"]'
    side, again = open_blindspots(tmp_path, "#blind-spots?side=left", '#blind-sides a[href$="side=right"]', foot)["seen"][1:]
    assert side["focus"] == "Only right outlets 2" and side["scrolled"] == 0
    assert again["hash"] == "#blind-spots" and again["focus"] == "Blind spots" and again["scrolled"] == 1


@JSDOM
def test_today_points_to_past_days(tmp_path):
    d = data(("l2", "l3"), ("r1", "r2"))
    page = tmp_path / "today.html"
    page.write_text(render_page(d))
    assert '#blind-spots' in band(page)["links"]


@JSDOM
def test_today_claims_nothing_without_a_record_of_failed_feeds(tmp_path):
    d = {**data(("l2", "l3"), ("l1", "c1", "r1"), ("r1", "r2")), "coverage_known": False}
    page = tmp_path / "today.html"
    page.write_text(render_page(d))
    shown = band(page)
    assert shown["counts"] and "only" not in shown["words"].replace("Only one side covered", "")
    assert "We don't have a full record of which feeds we could read for this edition" in shown["words"]
    assert all("Covered by" in s and "No coverage" not in s and "Unknown for" in s for s in shown["scales"])
    res = select(d, "threshold=strict")
    assert "only" not in " ".join(x["why"] for x in res["items"] if x["lane"] == "blindspot")
    assert "One side only" not in res["rss"] and "Coverage unclear: Story 1" in res["rss"]


@JSDOM
def test_a_side_has_its_own_address_and_back_works(tmp_path):
    left, right = '#blind-sides a[href$="side=left"]', '#blind-sides a[href$="side=right"]'
    first, narrowed, other, back, forward = open_blindspots(tmp_path, "#blind-spots", left, right, "back", "forward")["seen"]
    assert first["sides"] == ["Any side 3", "Only left outlets 1", "Only center outlets 0", "Only right outlets 2"]
    assert narrowed["current"] == ["#blind-spots?side=left"] and narrowed["focus"] == "Only left outlets 1"
    assert narrowed["status"].startswith("1 blind spot listed from left outlets")
    assert [len(d["links"]) for d in narrowed["days"]] == [1, 0, 0, 0] and "we left out 1 story" in narrowed["days"][1]["notes"][0]
    assert [len(d["links"]) for d in other["days"]] == [1, 1, 0, 0]
    assert back["hash"] == narrowed["hash"] and back["days"] == narrowed["days"] and forward["days"] == other["days"]
    assert forward["fetched"] == 1
    assert open_blindspots(tmp_path, "#blind-spots?side=left")["seen"][0]["days"] == narrowed["days"]
    assert open_blindspots(tmp_path, "#blind-spots?side=up")["seen"][0]["current"] == ["#blind-spots"]


@JSDOM
def test_page_says_when_past_days_dont_load_and_can_retry(tmp_path):
    failed, _, retried = open_blindspots(tmp_path, "#blind-spots", "online", "#blind-days button", mode="down")["seen"]
    assert failed["status"] == "Past days didn't load. Check your connection and try again." and failed["days"] == []
    assert len(retried["days"]) == 4


@JSDOM
def test_page_with_no_editions_and_home_page_fetch_nothing(tmp_path):
    empty = {"days": [], "stories": [], "records": [], "editions": {}}
    assert open_blindspots(tmp_path, "#blind-spots", index=empty)["seen"][0]["status"].startswith("No editions yet.")
    home = open_blindspots(tmp_path, "#today")["seen"][0]
    assert home["fetched"] == 0 and home["hidden"]


def test_words_never_imply_a_motive():
    text = (config.ROOT / "web" / "blindspots.js").read_text() + \
        (config.ROOT / "web" / "index.html").read_text().split('id="view-blind-spots"')[1].split("</section>")[0]
    assert not [w for w in ("ignored", "buried", "skipped", "refused", "hid ", "silent") if w in text.lower()]
