"""A subject that fills the news gets one neutral summary, with its stories in branches."""

import json

import pytest

from standardedition import overview
from standardedition.db import connect, upsert_articles
from standardedition.edition import Edition
from standardedition.overview import overviews
from standardedition.rewrite import VERIFY_PROMPT
from tests.test_published_site import BASE, edition, jsdom, open_page, site, with_data  # noqa: F401
from tests.test_subjects import told

STORIES = [told(n, f"{what} Kessland") for n, what in enumerate(
    ["Jets strike", "Senate debates", "House debates", "Allies back", "Neighbors condemn", "Crowds march for", "Crowds march against", "Flights avoid"], 1)]
REPLY = {"one_event": True, "headline": "Jets strike Kessland", "bullets": ["Jets struck Kessland."],
         "supporters": "Allies backed the strike.", "opponents": "Neighbors condemned the strike.",
         "branches": {"1": "event", "2": "congress", "3": "congress", "4": "world", "5": "world", "6": "made up", "8": "effects"}}


class Writer:
    model, checks_facts, usage = "test-model", True, None

    def __init__(self, *replies, unsupported=()):
        self.replies, self.unsupported, self.calls = list(replies), unsupported, 0

    def complete(self, system, messages, max_tokens=0):
        if system == VERIFY_PROMPT:
            lines = [line.split(". ", 1)[1] for line in messages[0]["content"].split("Statements:\n")[1].splitlines()]
            return json.dumps([{"n": n, "supported": not any(u in line for u in self.unsupported)} for n, line in enumerate(lines, 1)])
        self.calls += 1
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return reply if isinstance(reply, str) else json.dumps(reply)


def test_stories_go_in_fixed_branches_and_strays_in_also():
    made, = overviews(STORIES, {}, [], Writer(REPLY))
    assert (made["subject"], made["headline"]) == ("Kessland", "Jets strike Kessland")
    assert made["bullets"] == ["Jets struck Kessland.", "Allies backed the strike.", "Neighbors condemned the strike."]
    # One story each isn't a branch, and neither is a name the model made up or a story it skipped.
    assert [(b["id"], b["stories"]) for b in made["branches"]] == [("congress", [2, 3]), ("world", [4, 5]), ("also", [1, 6, 7, 8])]


@pytest.mark.parametrize("reply, unsupported", [
    (REPLY, ["Allies"]), (REPLY, ["Neighbors"]), (REPLY | {"supporters": None}, []), (REPLY | {"opponents": ""}, [])])
def test_one_sides_position_is_never_given_alone(reply, unsupported):
    made, = overviews(STORIES, {}, [], Writer(reply, unsupported=unsupported))
    assert made["bullets"] == ["Jets struck Kessland."]


@pytest.mark.parametrize("writer", [
    None, Writer({"one_event": False}), Writer("not json"), Writer({"one_event": True, "headline": "x"}),
    Writer(REPLY, unsupported=["Headline:"]), Writer(REPLY, unsupported=["Jets struck"])])
def test_any_doubt_means_no_overview(writer):
    assert overviews(STORIES, {}, [], writer) == []


def test_a_small_subject_is_not_asked_about():
    writer = Writer(REPLY)
    assert overviews(STORIES[:overview.MIN_STORIES - 1], {}, [], writer) == [] and writer.calls == 0


def test_a_second_run_keeps_it_until_the_stories_change():
    writer = Writer(REPLY)
    first = overviews(STORIES, {}, [], writer)
    assert overviews(STORIES, {}, [], writer, earlier=first) == first and writer.calls == 1
    overviews([*STORIES, told(9, "Port reopens in Kessland")], {}, [], writer, earlier=first)
    assert writer.calls == 2


def test_it_is_kept_with_the_edition(tmp_path):
    conn = connect(tmp_path / "t.db")
    upsert_articles(conn, [a for s in STORIES for a in s.articles])
    for s in STORIES:
        for a in s.articles:
            a.id = conn.execute("SELECT id FROM articles WHERE url=?", (a.url,)).fetchone()[0]
    made = Edition("2026-11-05", STORIES, {})
    made.save(conn)
    made.set_overviews(conn, overviews(STORIES, {}, [], Writer(REPLY)))
    assert Edition.load(conn, {}, "2026-11-05").overviews == made.overviews != []
    assert made.file_data([], [], "test")["overviews"] == made.overviews
    assert "checks" not in made.page_data(BASE)["overviews"][0]


def covered(site) -> tuple[list[dict], dict]:  # noqa: F811
    """The sample edition with six stories on one subject, in two branches."""
    stories = edition(site)["stories"]
    about = [s for s in stories if any(a["source_id"] for a in s["articles"])][:6]
    for s in stories:
        s["subjects"] = ["Kessland"] if s in about else []
    ids = [s["id"] for s in about]
    return stories, {"subject": "Kessland", "headline": "The whole of it", "bullets": ["All told."], "written_by": "m", "branches": [
        {"id": "event", "name": "What happened", "stories": ids[:4]}, {"id": "also", "name": "Also", "stories": ids[4:]}]}


@jsdom
def test_the_page_leads_with_the_whole_subject_and_its_branches(tmp_path, site):  # noqa: F811
    stories, made = covered(site)
    page = open_page(with_data(site, tmp_path, stories=stories, overviews=[made]), f"{BASE}/")
    assert page["errors"] == [] and page["leadHeadline"] == "The whole of it"
    assert page["branches"][0]["name"] == "What happened" and not any(b["open"] for b in page["branches"])
    assert page["subjectCoverage"] == [f"Coverage of all {sum(b['links'] for b in page['branches'])} stories on Kessland"]
    assert page["branchesBesideLead"]
    lean = {sid: src["lean"] for sid, src in edition(site)["sources"].items()}
    by_id = {s["id"]: s for s in stories}
    for b, group in zip(page["branches"], made["branches"], strict=True):
        shown = [i for i in group["stories"] if i in by_id][:b["links"]]
        assert b["count"] == f"{b['links']} {'story' if b['links'] == 1 else 'stories'}"
        # A group says a side is missing, and says nothing when no side is.
        ran = {lean[a["source_id"]] for i in shown for a in by_id[i]["articles"]}
        missing = [side for side in ("left", "center", "right") if side not in ran]
        assert (b["note"] is None) == (not missing) and all(side in b["note"] for side in missing)


@jsdom
def test_a_reader_who_sees_few_of_the_stories_gets_the_plain_list(tmp_path, site):  # noqa: F811
    stories, made = covered(site)
    made["branches"][1]["stories"] += range(9000, 9020)  # hidden by this reader's settings
    page = open_page(with_data(site, tmp_path, stories=stories, overviews=[made]), f"{BASE}/")
    assert page["errors"] == [] and page["branches"] == [] and page["moreOn"] and page["leadHeadline"] != "The whole of it"
