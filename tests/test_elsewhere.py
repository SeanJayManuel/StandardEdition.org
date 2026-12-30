"""A side that ran a story in a report outside it is never called missing."""

import json
import re
import subprocess
from types import SimpleNamespace

import pytest

from standardedition import config, db, elsewhere, research
from standardedition.db import Article, Story
from standardedition.edition import Edition, restore
from standardedition.reader import feeds
from standardedition.render import render_page
from standardedition.rewrite import FailedReply

from .core import select
from .test_blindspot import JSDOM, SOURCES, band, data, past_days, day
from .test_blindspot import story as past_story

DATE = "2026-11-04"


def art(source, title, n=0):
    return Article(source, f"https://x.test/{source}/{n}/{len(title)}", title, "", f"{DATE}T09:00:00+00:00")


def story(i, headline, *articles):
    return Story(DATE, headline, ["A fact."], "", "government", "US", "mock", list(articles), id=i)


QUAKE = story(1, "Quake hits Port Varga", art("l2", "Quake hits Port Varga"), art("l3", "Strong quake strikes Port Varga"))
CENTER = art("c1", "Quake strikes Port Varga, killing six")
RIGHT = art("r1", "Port Varga quake: what we know")
FAR = art("r2", "Senate passes water bill")


class Judge:
    """Answers by the report's headline: a word, or a list used up one ask at a time."""

    checks_facts, model, usage = True, "judge", None

    def __init__(self, answers=None, broken=None):
        self.answers, self.broken, self.asked = answers or {}, broken, []

    def complete(self, system, messages, max_tokens=0):
        assert system == elsewhere.PROMPT
        if self.broken:
            raise self.broken
        out = []
        for n, part in enumerate(messages[0]["content"].split("STORY ")[1:], 1):
            titles = re.findall(r"^\[\d+\] (.*)$", part, re.M)
            self.asked.append(titles)
            said = [self.answers.get(t, "no") for t in titles]
            out.append({"story": n, "news": "x", "reports": [
                {"n": k, "reason": "why", "answer": a if isinstance(a, str) else a.pop(0)} for k, a in enumerate(said, 1)]})
        return json.dumps(out)


def check(writer=None, stories=(QUAKE,), articles=(CENTER, RIGHT, FAR), earlier=None):
    everything = [a for s in stories for a in s.articles] + list(articles)
    record = elsewhere.check(list(stories), everything, SOURCES, writer, earlier)
    return record, {i: [(r["source_id"], r["sure"]) for r in rs] for i, rs in elsewhere.reports(record, everything).items()}


# ---------- the check


def test_asks_only_about_similar_reports_from_sides_the_story_lacks():
    judge = Judge()
    extra = [art("l1", "Port Varga quake toll rises"), art("u1", "Quake in Port Varga"), art("st", "Statement on the Port Varga quake")]
    record, shown = check(judge, articles=[CENTER, RIGHT, FAR, *extra])
    assert sorted(judge.asked[0]) == sorted([CENTER.title, RIGHT.title]) and len(judge.asked) == 1
    assert record["status"] == "answered" and shown == {}


def test_a_yes_must_be_given_twice():
    _, shown = check(Judge({CENTER.title: "yes", RIGHT.title: ["yes", "no"]}))
    assert sorted(shown[1]) == [("c1", True), ("r1", False)]


def test_an_unsure_answer_is_kept_as_unsure():
    assert check(Judge({RIGHT.title: "unsure"}))[1] == {1: [("r1", False)]}


def test_a_story_every_side_ran_or_no_rated_outlet_ran_is_not_asked_about():
    whole = story(1, QUAKE.headline, *QUAKE.articles, art("c2", "Quake"), art("r3", "Quake"))
    unrated = story(2, QUAKE.headline, art("u1", QUAKE.headline))
    judge = Judge()
    assert check(judge, stories=[whole, unrated])[0]["status"] == "nothing to ask" and judge.asked == []


@pytest.mark.parametrize("writer", [None, SimpleNamespace(checks_facts=False), Judge(broken=FailedReply("down")),
                                    Judge(broken=FailedReply("no", retry=False)), Judge({CENTER.title: "perhaps"})])
def test_without_an_answer_a_very_similar_report_withholds_the_claim_and_never_makes_one(writer):
    record, shown = check(writer)
    assert record["status"] == "no model" or record["status"].startswith("failed: ")
    assert shown and all(not sure for _, sure in shown[1]) and "r2" not in dict(shown[1])
    assert all(r["answer"] is None and r["asks"] == 0 for r in record["stories"][0]["reports"])


def test_a_later_run_keeps_answers_until_the_story_changes():
    first, shown = check(Judge({CENTER.title: "yes"}))
    again = Judge()
    assert check(again, earlier=json.loads(json.dumps(first)))[1] == shown and again.asked == []
    grown = story(1, QUAKE.headline, *QUAKE.articles, art("l1", "Quake in Port Varga"))
    check(again, stories=[grown], earlier=first)
    assert again.asked


def test_a_failed_answer_is_asked_again():
    failed, _ = check(Judge(broken=FailedReply("down")))
    assert check(Judge({CENTER.title: "yes"}), earlier=failed)[1] == {1: [("c1", True)]}


# ---------- what readers see


def page(groups, **reports):
    """`reports` are story_1=[(source, sure)]."""
    d = data(*groups)
    for name, found in reports.items():
        s = d["stories"][int(name.split("_")[1]) - 1]
        s["elsewhere"] = [{"source_id": i, "title": f"By {i}", "url": f"https://x.test/other/{i}", "published_at": None, "sure": sure}
                          for i, sure in found]
    return d


def test_a_side_that_ran_it_elsewhere_ends_the_claim():
    d = page([("l2", "l3"), ("l2", "l3")], story_1=[("r1", True)])
    one, two = sorted(select(d, "threshold=strict")["items"], key=lambda x: x["id"])
    assert one["lane"] == "separate" and two["lane"] == "blindspot"
    assert one["why"].startswith("Left outlets ran this. R1 also ran this, in a separate report. ") and "only" not in one["why"]
    rss = select(d, "threshold=strict")["rss"]
    assert "One side only: Story 2" in rss and "<title>Story 1</title>" in rss
    blind = feeds(d, [], blindspots=True)[0]
    assert "Story 2" in blind and "Story 1" not in blind


def test_a_report_that_may_be_the_same_news_makes_it_unknown():
    d = page([("l2", "l3")], story_1=[("r1", False), ("c1", False)])
    res = select(d, "threshold=strict")
    assert res["items"][0]["lane"] == "blindspot" and "Coverage unclear: Story 1" in res["rss"]
    assert "R1 and C1 ran similar reports that may be the same news, so we can't say whether other sides did." in res["items"][0]["why"]
    assert "Story 1" not in feeds(d, [], blindspots=True)[0]


def test_a_report_from_a_source_the_reader_turned_off_doesnt_count():
    d = page([("l2", "l3")], story_1=[("r1", True)])
    why = select(d, "threshold=strict&exclude=r1")["items"][0]["why"]
    assert why.startswith("Among the outlets you kept, only left outlets ran this.")


def test_hiding_one_sided_stories_doesnt_call_it_one_sided():
    d = page([("l2", "l3")], story_1=[("r1", True)])
    res = select(d, "threshold=strict&blindspots=0")
    assert res["filtered"][0]["reason"] == "threshold" and "one-sided" not in res["filtered"][0]["why"]


def test_scores_never_change():
    plain, found = (select(page([("l2", "l3")], **kw), "threshold=strict")["items"][0] for kw in ({}, {"story_1": [("r1", True)]}))
    assert plain["total"] == found["total"] and plain["leans"] == found["leans"] == ["left"]


def test_past_days_leave_it_out_and_count_it():
    d = "2026-11-03"
    ran = {**past_story(d, 1, "a", "b"), "elsewhere": [{"source_id": "d", "title": "T", "url": "u", "sure": True}]}
    may = {**past_story(d, 2, "a", "b"), "elsewhere": [{"source_id": "d", "title": "T", "url": "u", "sure": False}]}
    got = past_days([ran, may, past_story(d, 3, "a", "b")], {d: day()})[d]
    assert [x[0] for x in got["found"]] == [3] and got["unclear"] == [2]


def test_research_doesnt_say_such_an_outlet_wasnt_observed():
    d = "2026-11-03"
    s = {**past_story(d, 1, "a", "b"), "elsewhere": [{"source_id": "d", "title": "T", "url": "u", "sure": False}]}
    script = """
const x = JSON.parse(require("fs").readFileSync(0, "utf8")); require("./web/core.js");
console.log(JSON.stringify(EditionCore.research.coverageContext(x.index, x.story, {}).not_observed));"""
    out = subprocess.run(["node", "-e", script], cwd=config.ROOT, capture_output=True, text=True, check=True,
                         input=json.dumps({"index": {"editions": {d: day()}}, "story": s}))
    assert json.loads(out.stdout) == ["c", "e"]


@JSDOM
def test_the_one_sided_list_leaves_out_both(tmp_path):
    d = page([("l2", "l3"), ("l2", "l3"), ("r1", "r2")], story_1=[("r1", True)], story_2=[("c1", False)])
    (tmp_path / "p.html").write_text(render_page(d))
    assert [x for x in band(tmp_path / "p.html")["links"] if x.startswith("#story")] == ["#story-3"]


@JSDOM
@pytest.mark.parametrize("down, said", [([], "Unknown: these similar reports may be the same news:"), (
    ["c2"], "Unknown: a center feed couldn't be read. These similar reports may be the same news:")])
def test_the_story_page_links_the_reports_and_marks_no_gap(tmp_path, down, said):
    d = {**page([("l2", "l3")], story_1=[("r1", True), ("c1", False)]), "feeds_down": down}
    (tmp_path / "p.html").write_text(render_page(d))
    script = """
const { JSDOM } = require("jsdom");
const dom = new JSDOM(require("fs").readFileSync(process.argv[1], "utf8"), { url: "https://example.org/#story-1",
  runScripts: "dangerously", pretendToBeVisual: true, beforeParse(w) { w.scrollTo = () => {}; } });
const box = dom.window.document.getElementById("story-page"), all = (q) => [...box.querySelectorAll(q)];
console.log(JSON.stringify({ sides: all(".side-col").map((n) => n.textContent), links: all(".side-col a").map((a) => a.getAttribute("href")),
  scale: box.querySelector(".scale").getAttribute("aria-label"), gaps: all(".side.gap, .plate-gap").length,
  counts: all(".scale-counts span").map((n) => n.textContent), key: box.querySelector(".story-key").textContent }));
dom.window.close();"""
    out = json.loads(subprocess.run(["node", "-e", script, str(tmp_path / "p.html")], cwd=config.ROOT,
                                    capture_output=True, text=True, check=True).stdout)
    assert out["counts"] == ["Left: 2", "Center: unknown", "Right: separate"] and out["gaps"] == 0
    assert said in out["sides"][1] and "separate reports" in out["sides"][2]
    assert {"https://x.test/other/c1", "https://x.test/other/r1"} <= set(out["links"])
    assert out["scale"] == "Covered by left. Covered in separate reports by right. Unknown for center"
    assert "R1 also ran this" in out["key"] and "No coverage found in the" not in out["key"]


# ---------- storage


def saved(tmp_path, record=True):
    conn = db.connect(tmp_path / "a.db")
    everything = [*QUAKE.articles, CENTER, RIGHT, FAR]
    db.upsert_articles(conn, everything)
    stored = {a.key: a for a in db.articles_between(conn, "2026-11-01", "2026-11-30")}
    s = story(None, QUAKE.headline, *(stored[a.key] for a in QUAKE.articles))
    edition = Edition(DATE, [s], SOURCES)
    edition.save(conn, everything, [s.articles])
    if record:
        edition.set_elsewhere(conn, elsewhere.check([s], everything, SOURCES, Judge({CENTER.title: "yes"})))
    edition.write_file(tmp_path / "archive", everything, [s.articles], "judge")
    restore(tmp_path / "archive", tmp_path / "b.db")
    return db.connect(tmp_path / "b.db"), edition


def test_answers_survive_a_rebuild_and_reach_the_page_and_research(tmp_path):
    conn, edition = saved(tmp_path)
    loaded = Edition.load(conn, SOURCES)
    assert loaded.elsewhere == edition.elsewhere and loaded.elsewhere["stories"][0]["reports"]
    for shown in (loaded.page_data("https://example.org")["stories"][0], research.build(conn, SOURCES)["stories"][0]):
        assert [(r["source_id"], r["sure"]) for r in shown["elsewhere"]] == [("c1", True)]


def test_an_edition_from_before_the_check_is_compared_by_words(tmp_path):
    conn, _ = saved(tmp_path, record=False)
    assert db.load_extra(conn, DATE, "elsewhere") is None
    shown = Edition.load(conn, SOURCES).page_data("https://example.org")["stories"][0]["elsewhere"]
    assert shown and not any(r["sure"] for r in shown)
