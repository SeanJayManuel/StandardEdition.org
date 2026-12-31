"""An outlet that covered the news is never listed as if it hadn't."""

import json
import re

import pytest

from standardedition import config, db, outlets
from standardedition.db import Article, Story
from standardedition.edition import Edition, restore
from standardedition.export_static import main as export_main
from standardedition.ingest import FeedHealth
from standardedition.inputs import FixtureInputs
from standardedition.pipeline import main as pipeline_main
from standardedition.pipeline import run
from standardedition.rewrite import FailedReply, MockWriter
from standardedition.sources import load_sources
from standardedition.subjects import names_subject

from .test_blindspot import SOURCES
from .test_published_site import BASE, jsdom, open_page, with_data
from .test_published_site import edition as page_data

DATE = "2026-11-04"
OUTLETS = {i for i, s in SOURCES.items() if s.type != "primary"}


def art(source, title, n=0):
    return Article(source, f"https://x.test/{source}/{n}/{len(title)}", title, "", f"{DATE}T09:00:00+00:00")


def story(i, headline, *articles, bullets=("A fact.",)):
    return Story(DATE, headline, list(bullets), "", "world", "", "mock", list(articles), id=i)


def by(ids, title, n=0):
    return [art(i, title, n) for i in ids]


def cuba(i, headline, ids):
    # The names are learned from sentences that use them away from the start.
    return story(i, headline, *by(ids, headline, i), bullets=["Officials spoke about Cuba on Monday."])


CUBA = [cuba(1, "Strikes hit Cuba", ["l1", "c1", "r1"]), cuba(2, "Congress debates Cuba", ["l1", "c2", "r1"]),
        cuba(3, "Flights to Cuba stop", ["l2"]), cuba(4, "Protests over Cuba", ["c1"])]
QUAKE = story(9, "Quake hits Port Varga", *by(["l1", "c1", "r1"], "Quake hits Port Varga"))
NEAR = art("r2", "Port Varga quake: what we know")
FAR = art("l2", "Senate passes water bill")


class Judge:
    """Answers by the report's headline: a word, or a list used up one ask at a time."""

    checks_facts, model, usage = True, "judge", None

    def __init__(self, answers=None, broken=None):
        self.answers, self.broken, self.asked = answers or {}, broken, []

    def complete(self, system, messages, max_tokens=0):
        assert system == outlets.PROMPT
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


def shown(tmp_path, stories, extra=(), writer=None):
    """What the page gets, after a save and a rebuild from the edition file."""
    everything = [a for s in stories for a in s.articles] + list(extra)
    conn = db.connect(tmp_path / "a.db")
    db.upsert_articles(conn, everything)
    ids = {a.key: a for a in db.articles_between(conn, "2026-11-01", "2026-11-30")}
    for s in stories:
        s.articles = [ids[a.key] for a in s.articles]
    edition = Edition(DATE, stories, SOURCES)
    edition.save(conn, everything, [s.articles for s in stories])
    edition.set_outlet_checks(conn, outlets.check(stories, everything, SOURCES, writer))
    edition.write_file(tmp_path / "archive", everything, [], "judge")
    restore(tmp_path / "archive", tmp_path / "b.db")
    loaded = Edition.load(db.connect(tmp_path / "b.db"), SOURCES)
    assert loaded.feeds_partial == edition.feeds_partial
    assert loaded.outlet_checks == edition.outlet_checks and loaded.by_outlet == edition.by_outlet
    data = loaded.page_data(BASE)
    return data["wide"], data["quiet"]


def fresh():
    return [story(s.id, s.headline, *s.articles, bullets=s.bullets) for s in [*CUBA, QUAKE]]


# ---------- what outlets are measured against


def test_wide_stories_on_one_big_subject_are_one_entry_with_all_its_stories():
    assert outlets.entries([*CUBA, QUAKE], SOURCES) == [{"subject": "Cuba", "stories": [1, 2, 3, 4]}, {"subject": None, "stories": [9]}]


def test_one_wide_story_on_a_big_subject_stands_for_itself():
    narrow = [CUBA[0], *(cuba(i, f"Cuba part {i}", ["l1"]) for i in (2, 3, 4))]
    assert outlets.entries(narrow, SOURCES) == [{"subject": None, "stories": [1]}]


def test_any_report_on_the_subject_counts_even_one_outside_every_story(tmp_path):
    (subject, quake), _ = shown(tmp_path, fresh(), [art("r3", "Is the U.S. finished with the Cubans?"), FAR])
    assert subject["ran"] == {"c1": 2, "c2": 1, "l1": 2, "l2": 1, "r1": 2, "r3": 1}
    assert quake["ran"] == {"c1": 1, "l1": 1, "r1": 1}


@pytest.mark.parametrize("title, subject, named", [
    ("Cuban exiles cheer", "Cuba", True), ("Hong Kong votes", "Hong Kong", True),
    ("King Kong returns", "Hong Kong", False), ("New Mexico votes", "Mexico", False), ("The Media's Castroite Complicity", "Cuba", False)])
def test_a_headline_names_a_subject_by_its_whole_name(title, subject, named):
    assert names_subject(title, subject) is named


# ---------- the check


def test_a_separate_report_is_named_and_an_unsure_one_makes_no_claim(tmp_path):
    other = art("l3", "Port Varga quake toll rises")
    (_, quake), _ = shown(tmp_path, fresh(), [NEAR, other, FAR], Judge({NEAR.title: "yes", other.title: ["yes", "no"]}))
    assert sorted((r["source_id"], r["sure"]) for r in quake["elsewhere"]) == [("l3", False), ("r2", True)]


def test_only_similar_reports_of_missing_outlets_are_asked_about():
    judge = Judge()
    official = art("st", "Statement on the Port Varga quake")
    outlets.check([QUAKE], [*QUAKE.articles, art("l1", "Port Varga quake again", 5), NEAR, FAR, official], SOURCES, judge)
    assert judge.asked == [[NEAR.title]]


@pytest.mark.parametrize("writer", [None, Judge(broken=FailedReply("down"))])
def test_without_an_answer_a_very_similar_report_is_unsure_and_never_a_yes(tmp_path, writer):
    (_, quake), _ = shown(tmp_path, fresh(), [NEAR, FAR], writer)
    assert [(r["source_id"], r["sure"]) for r in quake["elsewhere"]] == [("r2", False)]


def test_a_later_run_keeps_answers_until_the_story_changes():
    everything, again = [*QUAKE.articles, NEAR], Judge()
    first = outlets.check([QUAKE], everything, SOURCES, Judge({NEAR.title: "yes"}))
    kept = outlets.check([QUAKE], everything, SOURCES, again, json.loads(json.dumps(first)))
    assert again.asked == [] and kept == first
    grown = story(9, QUAKE.headline, *QUAKE.articles, art("c2", "Quake in Port Varga"))
    outlets.check([grown], [*everything, *grown.articles[-1:]], SOURCES, again, first)
    assert again.asked


def test_long_lists_are_split_across_calls_even_within_one_story():
    calls = outlets._calls([(QUAKE, [None] * 70), (QUAKE, [None] * 5)])
    assert [[len(close) for _, close in c] for c in calls] == [[30], [30], [10, 5]]


def asked(story_, report):
    judge = Judge()
    outlets.check([story_], [*story_.articles, report, FAR], SOURCES, judge)
    return judge.asked == [[report.title]]


def test_a_match_with_one_headline_isnt_drowned_out_by_the_others():
    many = story(9, "Strike kills militia chief", *[art(i, t, n) for n, (i, t) in enumerate([
        ("l1", "Army hits building near capital in biggest raid since truce"), ("c1", "Ministers meet as border towns brace for reply"),
        ("r1", "Oil jumps while airlines cancel flights across region"), ("c2", "Commander mourned by supporters at huge procession"),
        ("l3", "Rescuers search rubble after evening blast downtown")])])
    assert asked(many, art("r2", "Crowds gather for commander's funeral procession"))


def test_a_shared_name_is_enough_to_ask():
    died = story(9, "Clint Eastwood dies at 96", *by(["l1", "c1", "r1"], "Clint Eastwood dies at 96"), bullets=["The actor Clint Eastwood died on Tuesday."])
    assert asked(died, art("r2", "Trump shares Eastwood's empty chair roast in tribute"))


def test_only_a_finished_check_supports_saying_not_found(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    def checked(record):
        db.save_extra(conn, DATE, "outlet_checks", record)
        return outlets.for_day(conn, DATE, [QUAKE], SOURCES)["checked"]
    everything = [*QUAKE.articles, NEAR]
    assert not checked(None)
    assert not checked(outlets.check([QUAKE], everything, SOURCES, Judge(broken=FailedReply("down"))))
    assert not checked(outlets.check([QUAKE], everything, SOURCES))
    assert checked(outlets.check([QUAKE], everything, SOURCES, Judge()))
    assert checked(outlets.check([QUAKE], QUAKE.articles, SOURCES))


def test_a_partly_read_feed_is_recorded(tmp_path):
    class Inputs(FixtureInputs):
        def articles(self, since=None):
            return super().articles()[0], [FeedHealth("capital-wire", True, 5, "one section timed out"), FeedHealth("national-courier", True, 5)]
    edition = run(Inputs(load_sources(config.FIXTURE_SOURCES_PATH)), MockWriter(config.FIXTURE_REWRITES_PATH, config.FIXTURE_ARTICLES_PATH),
                  tmp_path / "t.db", DATE, tmp_path / "archive")
    assert edition.feeds_partial == ["capital-wire"] and "capital-wire" not in edition.feeds_down
    restore(tmp_path / "archive", tmp_path / "r.db")
    assert Edition.load(db.connect(tmp_path / "r.db"), {}).page_data(BASE)["feeds_partial"] == ["capital-wire"]


def test_an_outlet_with_no_reports_is_quiet(tmp_path):
    _, quiet = shown(tmp_path, fresh(), [FAR])
    assert quiet == sorted(OUTLETS - {"l1", "l2", "c1", "c2", "r1"})


def test_quiet_is_unknown_without_the_days_articles(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    assert outlets.for_day(conn, DATE, [QUAKE], SOURCES)["quiet"] == []


# ---------- the page


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("outlets")
    pipeline_main(["run", "--fixtures", "--mock-llm", "--date", DATE, "--db", str(tmp / "t.db"), "--archive", str(tmp / "archive")])
    export_main(["--out", str(tmp / "site"), "--db", str(tmp / "t.db"), "--sample", "--archive", str(tmp / "archive"), "--base-url", BASE])
    return tmp / "site"


def rows(site, tmp_path, **changes):
    page = open_page(with_data(site, tmp_path, **changes), f"{BASE}/#outlets")
    assert page["errors"] == []
    return {r["name"]: r for r in page["outlets"]}


@jsdom
def test_the_page_counts_reports_links_matches_and_claims_no_more_than_it_knows(site, tmp_path):
    data = page_data(site)
    ids = [i for i, s in data["sources"].items() if s["type"] != "primary"]
    a, b, c, d, e, f = ids[:6]
    names = {i: data["sources"][i]["name"] for i in ids}
    first, second = data["stories"][:2]
    near = {"source_id": b, "title": "Their report", "url": "https://x.test/b", "published_at": None}
    wide = [{"subject": "Cuba", "stories": [first["id"], second["id"]], "ran": {a: 3, d: 1}, "elsewhere": [{**near, "sure": True}]},
            {"subject": None, "stories": [second["id"]], "ran": {a: 1}, "elsewhere": [{**near, "sure": False}]}]
    day = {"wide": wide, "quiet": [c], "feeds_down": [d], "feeds_partial": [f], "outlets_checked": True}
    got = rows(site, tmp_path, **day)
    whole = "stories and big subjects that every side covered"

    def shown(i):
        """What an outlet's row says without opening anything."""
        return got[names[i]]["labels"] + [got[names[i]]["closed"] or ""]
    assert got[names[a]]["ratio"] == f"Covered 2 of 2 {whole}" and any("3 reports on Cuba" in x for x in shown(a))
    assert got[names[b]]["ratio"] == f"Covered 1 of 2 {whole}, and 1 unclear"
    assert got[names[b]]["items"][:2] == ["News on Cuba (2 stories): Their report", f"{second['headline']}: Their report"]
    assert got[names[e]]["ratio"] == f"Covered 0 of 2 {whole}" and "Not found in its feed:" in got[names[e]]["labels"]
    for i, why in ((c, "got no reports"), (d, "couldn't read all"), (f, "couldn't read all")):
        assert got[names[i]]["ratio"] is None and any(why in x for x in got[names[i]]["labels"])
        assert "Not found in its feed:" not in got[names[i]]["labels"]
    assert any("1 report on Cuba" in x for x in shown(d))
    assert got[names[e]]["closed"].startswith("2 not found")
    # With no list and no owner there's nothing to open, so the count is plain text.
    data["sources"][a]["owner"] = None
    got = rows(site, tmp_path / "unowned", **day, sources=data["sources"])
    assert got[names[a]]["closed"] is None and "3 reports on Cuba" in got[names[a]]["labels"]


@jsdom
def test_an_unfinished_check_only_counts_at_least(site, tmp_path):
    got = rows(site, tmp_path)  # the sample's writer can't check
    counted = [r for r in got.values() if r["ratio"]]
    assert counted and all(r["ratio"].startswith("Covered at least ") and "Not found in its feed:" not in r["labels"] for r in counted)
    assert any("Not checked yet for other reports:" in r["labels"] for r in counted)


@jsdom
def test_an_edition_with_no_record_of_failed_feeds_gets_no_counts(site, tmp_path):
    got = rows(site, tmp_path, coverage_known=False)
    assert all(r["ratio"] is None and "Not found in its feed:" not in r["labels"] for r in got.values())


def test_the_day_that_showed_the_fault(tmp_path):
    # That day's first edition, kept as it was: the second one replaced it in archive/.
    restore(config.ROOT / "fixtures" / "archive", tmp_path / "r.db")
    conn = db.connect(tmp_path / "r.db")
    day = Edition.load(conn, {}, "2026-12-30")
    cuba_entry = next(e for e in day.by_outlet["wide"] if e["subject"] == "Cuba")
    assert {"npr", "reason", "the-dispatch"} <= set(cuba_entry["ran"])  # the page had said 0 of 11 for each
    assert day.by_outlet["quiet"] == ["csmonitor", "politico"]
