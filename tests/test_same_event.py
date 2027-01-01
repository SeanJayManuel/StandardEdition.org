"""Joining the groups that split one event. A fake writer answers, and a stand-in for the
grouping keeps articles apart by the tag in their URL, so each test says what was split."""

import json
import re
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from standardedition import archive, config, elsewhere, same_event
from standardedition.cluster import Grouping
from standardedition.db import Article, connect, load_edition
from standardedition.export_static import main as export
from standardedition.inputs import FixtureInputs
from standardedition.pipeline import run
from standardedition.research import build as research
from standardedition.rewrite import FailedReply, MockWriter
from standardedition.sources import load_sources

SOURCES = load_sources(config.FIXTURE_SOURCES_PATH)
DATE = "2026-11-04"
START = datetime(2026, 11, 4, 8, tzinfo=timezone.utc)
LEFT, LEFT2, CENTER, CENTER2 = "northside-tribune", "metro-ledger", "capital-wire", "national-courier"
RIGHT, RIGHT2 = "heartland-post", "liberty-daily"
REGISTER, COURT = "rules-register", "westmark-courts"
STORY = {"headline": "Leaders meet in Westmark", "bullets": ["The leaders met."], "whats_next": None, "topic": "world"}


def art(tag, n, source, title, hours=0):
    return Article(source, f"https://x.test/{tag}/{n}", title, "", (START + timedelta(hours=hours, minutes=n)).isoformat())


# Two halves of one meeting, and something else that happened that day.
MEETING = [art("meeting", 1, LEFT, "Premier Varga meets President Oduya at Lakehouse"),
           art("meeting", 2, CENTER, "Premier Varga and President Oduya hold Lakehouse meeting"),
           art("meeting", 3, LEFT2, "Oduya welcomes Premier Varga to Lakehouse meeting")]
GIFTS = [art("gifts", 4, RIGHT, "Premier Varga brings President Oduya gifts at Lakehouse meeting"),
         art("gifts", 5, RIGHT2, "Varga gifts for President Oduya at Lakehouse")]
STORM = [art("storm", 6, LEFT, "Snowstorm closes the coastal railway"),
         art("storm", 7, RIGHT, "Coastal railway shut by snowstorm")]


def tag(a):
    return a.url.split("/")[3]


BY_TAG = Grouping("tags", 0.5, lambda arts: np.array([[float(tag(a) == tag(b)) for b in arts] for a in arts]))


class Feeds(FixtureInputs):
    def __init__(self, *groups):
        super().__init__(SOURCES)
        self.arts = [a for g in groups for a in g]

    def articles(self, since=None):
        return self.arts, []

    def markets(self):
        return [], []


class Editor:
    """A writer that also answers whether two groups are one event. `same` is given the two
    groups' tags; `replies` scripts whole replies instead, and an exception is raised."""

    model, checks_facts = "test-model", True

    def __init__(self, same=lambda a, b: True, replies=()):
        self.same, self.replies, self.usage, self.asked = same, list(replies), None, []

    def complete(self, system, messages, max_tokens=0):
        self.usage = {k: v + (self.usage or {}).get(k, 0) for k, v in (("input_tokens", 10), ("output_tokens", 1))}
        content = messages[0]["content"]
        if system == elsewhere.PROMPT:  # another step's question, answered no
            return json.dumps([{"story": n, "news": "", "reports": [{"n": k, "answer": "no"} for k in range(1, 1 + len(re.findall(r"^\[\d+\] ", s, re.M)))]}
                               for n, s in enumerate(content.split("STORY ")[1:], 1)])
        if system != same_event.PROMPT:
            if "Statements:" in content:
                count = len(re.findall(r"^\d+\. ", content.split("Statements:")[1], re.M))
                return json.dumps([{"n": i + 1, "supported": True, "sources": []} for i in range(count)])
            return json.dumps(STORY)
        pairs = [[next(t for title, t in TITLES.items() if title in half) for half in pair.split("Second group:")]
                 for pair in content.split("PAIR ")[1:]]
        self.asked.append([tuple(p) for p in pairs])
        if self.replies:
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply
        return json.dumps([{"n": i, "events": pair, "same_event": bool(self.same(*pair)), "reason": "because"}
                           for i, pair in enumerate(pairs, 1)])


TITLES = {a.title: tag(a) for a in MEETING + GIFTS + STORM}


def only(*names):
    """Yes to these pairs and no to every other."""
    yes = {frozenset(n) for n in names}
    return lambda a, b: frozenset((a, b)) in yes


def edition(tmp_path, groups, writer=None, db="t.db"):
    TITLES.update({a.title: tag(a) for g in groups for a in g})
    e = run(Feeds(*groups), writer, tmp_path / db, DATE, tmp_path / "a", grouping=BY_TAG)
    return e, json.loads((tmp_path / "a" / f"{DATE}.json").read_text())


def tags(file):
    """Each story's groups, such as {"gifts+meeting", "storm"}."""
    return sorted("+".join(sorted({k.split("/")[3] for k in s["articles"]})) for s in file["stories"])


def joins(file):
    return file["editorial"]["grouping"]["joins"]


# ---- One event, joined before anything is scored or written ----

def test_two_halves_of_one_event_become_one_story_with_both_sides_coverage(tmp_path):
    _, apart = edition(tmp_path, [MEETING, GIFTS, STORM], None)
    assert tags(apart) == ["gifts", "meeting", "storm"]
    assert {tuple(s["score"]["leans"]) for s in apart["stories"]} == {("left", "center"), ("right",), ("left", "right")}

    writer = Editor()
    _, file = edition(tmp_path, [MEETING, GIFTS, STORM], writer, "u.db")
    assert tags(file) == ["gifts+meeting", "storm"]
    story = next(s for s in file["stories"] if len(s["articles"]) == 5)
    assert story["score"]["leans"] == ["left", "center", "right"] and story["score"]["outlets"] == 5
    assert sorted(map(len, file["clusters"])) == [2, 5]
    assert writer.asked == [[("meeting", "gifts")]] * same_event.ASKS  # the snowstorm isn't alike, so it isn't asked about


def test_the_edition_file_says_what_was_joined_and_why(tmp_path):
    _, file = edition(tmp_path, [MEETING, GIFTS, STORM], Editor())
    record = joins(file)
    assert file["editorial"]["grouping"]["method"] == "tags" and record["status"] == "answered"
    pair, = record["pairs"]
    assert [sorted(g) for g in pair["groups"]] == [[a.key for a in MEETING], [a.key for a in GIFTS]]
    assert pair["joined"] and pair["same_event"] and pair["asks"] == same_event.ASKS
    assert (pair["model"], pair["reason"], pair["events"]) == ("test-model", "because", ["meeting", "gifts"])
    assert pair["similarity"] >= record["similarity"]


def test_a_no_keeps_them_apart_and_is_on_the_record(tmp_path):
    writer = Editor(only())
    _, file = edition(tmp_path, [MEETING, GIFTS, STORM], writer)
    assert tags(file) == ["gifts", "meeting", "storm"] and len(writer.asked) == 1
    pair, = joins(file)["pairs"]
    assert pair["same_event"] is False and pair["joined"] is False and pair["reason"] == "because"


@pytest.mark.parametrize("no_at", range(1, same_event.ASKS + 1))
def test_one_no_among_the_repeated_answers_keeps_them_apart(tmp_path, no_at):
    writer = Editor(lambda a, b: len(writer.asked) != no_at)
    _, file = edition(tmp_path, [MEETING, GIFTS], writer)
    assert tags(file) == ["gifts", "meeting"] and len(writer.asked) == no_at


def test_the_questions_tokens_reach_the_edition(tmp_path):
    writer = Editor()
    _, file = edition(tmp_path, [MEETING, GIFTS], writer)
    assert file["editorial"]["usage"] == writer.usage
    alone = Editor(only())
    same_event.join([MEETING, GIFTS], [MEETING, GIFTS], SOURCES, alone)
    assert alone.usage == {"input_tokens": 10, "output_tokens": 1}


# ---- Chains ----

A = [art("a", 1, LEFT, "Varga Oduya Lakehouse treaty talks open"), art("a", 2, RIGHT, "Varga Oduya Lakehouse treaty talks start")]
B = [art("b", 3, CENTER, "Varga Oduya Lakehouse treaty talks go on"), art("b", 4, LEFT2, "Varga Oduya Lakehouse treaty talks continue")]
C = [art("c", 5, CENTER2, "Varga Oduya Lakehouse talks protest"), art("c", 6, RIGHT2, "Varga Oduya Lakehouse talks protest grows")]


def test_a_chain_does_not_join_its_ends(tmp_path):
    """A-B yes and B-C yes, but A-C no: the most alike pair joins and the third stays out."""
    _, file = edition(tmp_path, [A, B, C], Editor(only("ab", "bc")))
    assert tags(file) == ["a+b", "c"]
    found = {frozenset(k.split("/")[3] for g in p["groups"] for k in g): p for p in joins(file)["pairs"]}
    assert found[frozenset("bc")]["same_event"] is True and found[frozenset("bc")]["joined"] is False


def test_three_groups_join_when_every_pair_is_a_yes(tmp_path):
    _, file = edition(tmp_path, [A, B, C], Editor())
    assert tags(file) == ["a+b+c"]


def test_a_chain_whose_ends_were_never_asked_about_does_not_join_them(tmp_path, monkeypatch):
    pairs = [(0.5, 0, 1), (0.4, 1, 2)]
    monkeypatch.setattr(same_event, "alike", lambda groups: pairs)
    groups, _ = same_event.join([A, B, C], [A, B, C], SOURCES, ask_all := Editor())
    assert sorted(map(len, groups)) == [2, 4] and ask_all.asked


# ---- Official sources ----

def test_official_only_groups_are_never_joined_or_asked_about():
    rule = [art("rule", 1, REGISTER, "Final rule on Lakehouse grazing permits")]
    ruling = [art("ruling", 2, COURT, "Final ruling on Lakehouse grazing permits")]
    writer = Editor()
    groups, record = same_event.join([rule, ruling], [rule, ruling], SOURCES, writer)
    assert groups == [rule, ruling] and not writer.asked and record["pairs"] == []


def test_two_documents_from_one_agency_never_end_up_in_one_story():
    first = MEETING + [art("meeting", 8, REGISTER, "Lakehouse meeting rule for Premier Varga")]
    second = GIFTS + [art("gifts", 9, REGISTER, "Lakehouse gifts rule for Premier Varga")]
    writer = Editor()
    assert same_event.join([first, second], [first, second], SOURCES, writer)[0] == [first, second]
    assert not writer.asked


def test_a_remembered_join_still_cannot_put_two_documents_from_one_agency_together(tmp_path):
    edition(tmp_path, [MEETING, GIFTS], Editor())
    first = MEETING + [art("meeting", 8, REGISTER, "Lakehouse meeting rule for Premier Varga")]
    second = GIFTS + [art("gifts", 9, REGISTER, "Lakehouse gifts rule for Premier Varga")]
    _, file = edition(tmp_path, [first, second], Editor())
    assert tags(file) == ["gifts", "meeting"]


def test_a_record_that_joins_a_story_counts_for_it_everywhere(tmp_path):
    record = [art("record", 9, REGISTER, "Varga and Oduya Lakehouse meeting agreement")]
    e, file = edition(tmp_path, [MEETING, record], Editor())
    story, = file["stories"]
    assert story["score"]["has_record"] and story["score"]["outlets"] == 3
    conn = connect(tmp_path / "t.db")
    assert research(conn, SOURCES)["records"][0]["outlets"] == 3
    coverage = conn.execute("SELECT data FROM extras WHERE key = 'record_coverage'").fetchone()[0]
    assert json.loads(coverage) == {record[0].key: 3}


def test_reports_too_far_apart_in_time_are_not_asked_about():
    late = [art("gifts", 4, RIGHT, MEETING[0].title, hours=60), art("gifts", 5, RIGHT2, MEETING[1].title, hours=60)]
    writer = Editor()
    assert len(same_event.join([MEETING, late], [MEETING, late], SOURCES, writer)[0]) == 2 and not writer.asked


# ---- Sports ----

def sport(n, source, title, section="sports"):
    return Article(source, f"https://x.test/s{section}{n}/{section}/{n}", title, "", (START + timedelta(minutes=n)).isoformat())


def test_the_sports_rule_judges_the_joined_group(tmp_path):
    """Half of each group is filed under sports, so each would be written alone. Together
    most of the outlets filed it there, so the whole event is left out, in one piece."""
    def half(name, n, desk, news):
        return [Article(desk, f"https://x.test/{name}/sports/{n}", f"Oduya wins Lakehouse marathon {name}", "", START.isoformat()),
                Article(news, f"https://x.test/{name}/news/{n}", f"Lakehouse marathon won by Oduya {name}", "", START.isoformat())]
    one, two = half("one", 1, LEFT, CENTER), half("two", 2, RIGHT, CENTER)
    _, apart = edition(tmp_path, [one, two, STORM], Editor(only()))
    assert tags(apart) == ["one", "storm", "two"]
    _, file = edition(tmp_path, [one, two, STORM], Editor(), "u.db")
    assert tags(file) == ["storm"]
    group, = file["left_out"]["sports"]["groups"]
    assert sorted(group["articles"]) == sorted(a.url for a in one + two)


def test_two_groups_that_are_both_sports_cost_no_question():
    def group(name):
        return [Article(s, f"https://x.test/{name}/sports/{s}", f"Oduya wins Lakehouse marathon {name}", "", START.isoformat())
                for s in (LEFT, RIGHT)]
    writer, groups = Editor(), [group("one"), group("two")]
    assert same_event.join(groups, groups, SOURCES, writer)[0] == groups and not writer.asked


# ---- No answer means no join ----

YES = json.dumps([{"n": 1, "events": ["a", "b"], "same_event": True, "reason": "r"}])


@pytest.mark.parametrize("replies", [
    [TimeoutError()],
    [FailedReply("refusal", retry=False)],
    [FailedReply("max_tokens"), FailedReply("max_tokens")],
    ["no idea", "[]"],
    [YES.replace("true", '"true"')] * 2,
    [YES.replace('"n": 1', '"n": 2')] * 2,
    [YES.replace('["a", "b"]', '"a"')] * 2,
    [YES, "not json", "not json"],  # a first yes that can't be confirmed
])
def test_an_error_or_an_unusable_reply_joins_nothing_and_the_edition_comes_out(tmp_path, replies):
    writer = Editor(replies=replies)
    _, file = edition(tmp_path, [MEETING, GIFTS, STORM], writer)
    assert tags(file) == ["gifts", "meeting", "storm"] and not writer.replies
    assert joins(file)["status"].startswith("failed: ")
    pair, = joins(file)["pairs"]
    assert pair["same_event"] is None and not pair["joined"]
    assert {s["written_by"] for s in file["stories"]} == {"test-model"}


def test_one_unusable_reply_is_asked_again(tmp_path):
    _, file = edition(tmp_path, [MEETING, GIFTS], Editor(replies=["not json", YES, YES, YES]))
    assert tags(file) == ["gifts+meeting"]


@pytest.mark.parametrize("writer", [None, MockWriter(config.FIXTURE_REWRITES_PATH, config.FIXTURE_ARTICLES_PATH)])
def test_no_writer_or_the_demo_writer_joins_nothing(tmp_path, writer):
    _, file = edition(tmp_path, [MEETING, GIFTS], writer)
    assert tags(file) == ["gifts", "meeting"] and joins(file)["status"] == "no model"


def test_the_number_of_pairs_is_capped(monkeypatch):
    monkeypatch.setattr(same_event, "MAX_PAIRS", 2)
    TITLES.update({a.title: tag(a) for a in A + B + C})
    writer = Editor()
    same_event.join([A, B, C], [A, B, C], SOURCES, writer)
    assert len(writer.asked[0]) == 2


# ---- A later run on the same day ----

def ids(file):
    return {"+".join(sorted({k.split("/")[3] for k in s["articles"]})): s["id"] for s in file["stories"]}


@pytest.mark.parametrize("second", [None, Editor(only()), Editor(replies=[TimeoutError()])])
def test_a_joined_story_stays_joined_whatever_the_next_run_would_answer(tmp_path, second):
    e, first = edition(tmp_path, [MEETING, GIFTS, STORM], Editor())
    late = [art("gifts", 9, CENTER2, "Varga gifts to President Oduya at Lakehouse explained")]
    _, file = edition(tmp_path, [MEETING, GIFTS + late, STORM], second)
    assert ids(file) == ids(first) and tags(file) == ["gifts+meeting", "storm"]
    assert len(max(file["stories"], key=lambda s: len(s["articles"]))["articles"]) == 6
    pair, = joins(file)["pairs"]
    assert pair["joined"] and pair["earlier_run"] and late[0].key in pair["groups"][1]
    assert file["moved"] == {}


def test_the_next_run_remembers_joins_after_the_database_is_rebuilt_from_the_edition_file(tmp_path):
    _, first = edition(tmp_path, [MEETING, GIFTS, STORM], Editor())
    archive.restore(tmp_path / "a", tmp_path / "rebuilt.db")
    writer = Editor(only())
    _, file = edition(tmp_path, [MEETING, GIFTS, STORM], writer, "rebuilt.db")
    assert ids(file) == ids(first) and file["updated_at"] == first["updated_at"] and writer.usage is None


def test_a_no_stands_while_nothing_changed_and_is_asked_again_when_a_group_grows(tmp_path):
    edition(tmp_path, [MEETING, GIFTS], Editor(only()))
    same = Editor()
    _, file = edition(tmp_path, [MEETING, GIFTS], same)
    assert tags(file) == ["gifts", "meeting"] and same.usage is None
    grown = Editor()
    edition(tmp_path, [MEETING, GIFTS + [art("gifts", 9, CENTER2, "Varga gifts to Oduya explained")]], grown)
    assert grown.asked


def test_a_remembered_join_does_not_pull_in_a_story_the_half_has_since_landed_in():
    other = [art("other", 30 + n, source, f"Harbor contract awarded, part {n}")
             for n, source in enumerate((LEFT, LEFT2, CENTER))]
    _, first = same_event.join([MEETING, GIFTS], [MEETING, GIFTS], SOURCES, Editor())
    TITLES.update({a.title: tag(a) for a in other})
    bigger = other + GIFTS  # the grouping put the gifts with another event this time
    writer = Editor(only())
    groups, _ = same_event.join([MEETING, bigger], [MEETING, bigger], SOURCES, writer, first)
    assert sorted(map(len, groups)) == [3, 5]


def test_a_wrong_join_can_be_undone_in_the_edition_file(tmp_path):
    _, first = edition(tmp_path, [MEETING, GIFTS, STORM], Editor())
    path = tmp_path / "a" / f"{DATE}.json"
    joins(first)["pairs"][0].update(same_event=False, joined=False)
    path.write_text(json.dumps(first))
    archive.restore(tmp_path / "a", tmp_path / "fixed.db")
    _, file = edition(tmp_path, [MEETING, GIFTS, STORM], Editor(), "fixed.db")
    assert tags(file) == ["gifts", "meeting", "storm"]
    assert ids(file)["meeting"] == ids(first)["gifts+meeting"]


def test_an_official_document_joined_earlier_stays_even_past_its_sources_daily_limit(tmp_path, monkeypatch):
    from dataclasses import replace
    monkeypatch.setitem(SOURCES, REGISTER, replace(SOURCES[REGISTER], max_items=1))
    record = [art("record", 9, REGISTER, "Varga and Oduya Lakehouse meeting agreement")]
    _, first = edition(tmp_path, [MEETING, record], Editor())
    newer = [art("newer", 30, REGISTER, "Grazing permits")]
    _, file = edition(tmp_path, [MEETING, record, newer], None)
    assert tags(first) == ["meeting+record"] and tags(file) == ["meeting+record", "newer"]


# ---- Both halves already published ----

def both_published_then_joined(tmp_path):
    _, first = edition(tmp_path, [MEETING, STORM, GIFTS], Editor(replies=[TimeoutError()]))
    assert tags(first) == ["gifts", "meeting", "storm"]
    # A new story arrives in the same run, and mustn't be given the freed id.
    fresh = [art("fresh", 20, LEFT, "Harbor dredging contract awarded"), art("fresh", 21, RIGHT, "Contract awarded for harbor dredging")]
    _, file = edition(tmp_path, [MEETING, STORM, GIFTS, fresh], Editor())
    return ids(first), file, fresh


def test_joining_two_published_stories_keeps_one_and_never_reuses_the_other_id(tmp_path):
    before, file, _ = both_published_then_joined(tmp_path)
    now = ids(file)
    assert tags(file) == ["fresh", "gifts+meeting", "storm"]
    assert now["gifts+meeting"] == before["meeting"] and now["storm"] == before["storm"]  # the half with more reports
    assert file["moved"] == {str(before["gifts"]): before["meeting"]}
    assert now["fresh"] not in before.values()


def test_the_other_link_shows_the_joined_story(tmp_path):
    before, file, _ = both_published_then_joined(tmp_path)
    site = tmp_path / "site"
    export(["--db", str(tmp_path / "t.db"), "--archive", str(tmp_path / "a"), "--out", str(site), "--sample",
            "--base-url", "https://news.example"])
    stories = site / "editions" / DATE / "stories"
    old, new = (stories / str(before[k]) / "index.html" for k in ("gifts", "meeting"))
    assert old.read_text() == new.read_text()
    assert f'rel="canonical" href="https://news.example/editions/{DATE}/stories/{before["meeting"]}/"' in old.read_text()
    assert MEETING[0].url in old.read_text() and GIFTS[0].url in old.read_text()
    index = json.loads((site / "story-index.json").read_text())  # what an in-page #story-N link reads
    assert index[str(before["gifts"])] == index[str(before["meeting"])]
    assert f"/stories/{before['gifts']}/" not in (site / "sitemap.xml").read_text()


def test_the_other_link_works_with_no_edition_file_and_in_the_local_preview(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from standardedition import web
    before, file, _ = both_published_then_joined(tmp_path)
    export(["--db", str(tmp_path / "t.db"), "--archive", str(tmp_path / "none"), "--out", str(tmp_path / "site"), "--sample"])
    assert (tmp_path / "site" / "editions" / DATE / "stories" / str(before["gifts"]) / "index.html").exists()
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(web, "SAMPLE", True)
    client = TestClient(web.app)
    for folder in ("none", "a"):
        monkeypatch.setattr(config, "ARCHIVE_DIR", tmp_path / folder)
        assert client.get(f"/editions/{DATE}/stories/{before['gifts']}/").status_code == 200
        assert client.get("/story-index.json").json()[str(before["gifts"])].endswith(f"/{before['meeting']}/")


def test_a_moved_link_survives_later_runs_a_restore_and_the_next_days_ids(tmp_path):
    before, file, fresh = both_published_then_joined(tmp_path)
    archive.restore(tmp_path / "a", tmp_path / "r.db")
    _, again = edition(tmp_path, [MEETING, STORM, GIFTS, fresh], None, "r.db")
    assert again["moved"] == file["moved"] and ids(again) == ids(file)

    conn = connect(tmp_path / "r.db")
    conn.execute("DELETE FROM stories WHERE id > ?", (before["meeting"],))  # leave the moved id the highest ever used
    conn.commit()
    run(FixtureInputs(SOURCES), None, tmp_path / "r.db", "2026-11-05")
    assert str(min(s.id for s in load_edition(connect(tmp_path / "r.db"), "2026-11-05"))) not in file["moved"]


def test_a_published_story_leaves_even_if_one_of_its_reports_went_elsewhere(tmp_path):
    gifts = GIFTS + [art("gifts", 9, CENTER2, "Varga gifts to President Oduya at Lakehouse explained")]
    _, first = edition(tmp_path, [MEETING, gifts], Editor(replies=[TimeoutError()]))
    TITLES.update({a.title: tag(a) for a in gifts})
    # The grouping leaves the third gifts report on its own this time.
    def group(a):
        return "alone" if a.key == gifts[2].key else tag(a)
    regrouped = Grouping("tags", 0.5, lambda arts: np.array([[float(group(a) == group(b)) for b in arts] for a in arts]))
    run(Feeds(MEETING, gifts), Editor(), tmp_path / "t.db", DATE, tmp_path / "a", grouping=regrouped)
    file = json.loads((tmp_path / "a" / f"{DATE}.json").read_text())
    assert len(file["stories"]) == 1
    assert file["moved"] == {str(ids(first)["gifts"]): ids(first)["meeting"]}


def test_a_link_that_moved_follows_its_story_when_that_one_moves_too(tmp_path):
    before, _, fresh = both_published_then_joined(tmp_path)
    bigger = [art("bigger", 40 + i, s, f"Premier Varga President Oduya Lakehouse meeting gifts day {i}")
              for i, s in enumerate((LEFT, LEFT2, CENTER, CENTER2, RIGHT, RIGHT2))]
    # Published in its own right first, then found to be the same event.
    _, third = edition(tmp_path, [MEETING, STORM, GIFTS, fresh, bigger], Editor(replies=[TimeoutError()]))
    bigger.append(art("bigger", 50, LEFT, "Premier Varga President Oduya Lakehouse meeting gifts, a week on"))
    _, last = edition(tmp_path, [MEETING, STORM, GIFTS, fresh, bigger], Editor())
    home = ids(third)["bigger"]
    assert last["moved"] == {str(before["gifts"]): home, str(before["meeting"]): home}


# ---- Leftover reports: one outlet's report that no other outlet's was grouped with ----

NEW_YEAR = [art("newyear", 1, LEFT, "World welcomes 2027 with fireworks and celebrations"),
            art("newyear", 2, RIGHT, "How the world welcomed 2027: fireworks and celebrations")]
ALONE = [art("alone", 3, CENTER, "Fireworks and drones at new year celebrations across the world")]


def leftovers(file):
    return joins(file)["leftovers"]


def test_a_leftover_report_joins_the_story_that_lacks_its_side(tmp_path):
    writer = Editor()
    _, file = edition(tmp_path, [NEW_YEAR, ALONE, STORM], writer)
    assert tags(file) == ["alone+newyear", "storm"]
    story = next(s for s in file["stories"] if ALONE[0].key in s["articles"])
    assert story["score"]["leans"] == ["left", "center", "right"] and story["score"]["outlets"] == 3
    assert writer.asked == [[("newyear", "alone")]] * same_event.ASKS
    pair, = leftovers(file)["pairs"]
    assert pair["joined"] and pair["asks"] == same_event.ASKS and leftovers(file)["status"] == "answered"


@pytest.mark.parametrize("no_at", range(1, same_event.ASKS + 1))
def test_one_no_keeps_a_leftover_out(tmp_path, no_at):
    writer = Editor(lambda a, b: len(writer.asked) != no_at)
    _, file = edition(tmp_path, [NEW_YEAR, ALONE], writer)
    assert tags(file) == ["newyear"] and len(writer.asked) == no_at


@pytest.mark.parametrize("alone", [
    art("alone", 3, LEFT2, ALONE[0].title),  # a side the story already has
    art("alone", 3, CENTER, "Live: " + ALONE[0].title),
    art("alone", 3, CENTER, ALONE[0].title, hours=60),
    art("alone", 3, CENTER, "Harbor contract awarded"),
])
def test_leftovers_that_are_not_asked_about(alone):
    writer = Editor()
    groups, record = same_event.join([NEW_YEAR, [alone]], [NEW_YEAR], SOURCES, writer)
    assert len(groups) == 2 and not writer.asked and record["leftovers"]["status"] == "nothing to ask"


@pytest.mark.parametrize("writer", [None, Editor(replies=[TimeoutError()])])
def test_no_answer_keeps_a_leftover_out_and_the_edition_comes_out(tmp_path, writer):
    _, file = edition(tmp_path, [NEW_YEAR, ALONE], writer)
    assert tags(file) == ["newyear"] and leftovers(file)["pairs"][0]["same_event"] is None


def test_a_leftover_goes_into_one_story_only():
    other = [art("other", 5, LEFT2, "World celebrations of 2027"), art("other", 6, RIGHT2, "Celebrations across the world for 2027")]
    TITLES.update({a.title: tag(a) for a in NEW_YEAR + ALONE + other})
    writer = Editor(lambda a, b: "alone" in (a, b))  # the two stories stay apart
    groups, record = same_event.join([NEW_YEAR, other, ALONE], [NEW_YEAR, other], SOURCES, writer)
    assert sorted(map(len, groups)) == [2, 3]
    assert [p["same_event"] for p in record["leftovers"]["pairs"]] == [True, True]
    assert sum(p["joined"] for p in record["leftovers"]["pairs"]) == 1


def test_a_leftover_stays_in_its_story_on_the_next_run(tmp_path):
    _, first = edition(tmp_path, [NEW_YEAR, ALONE, STORM], Editor())
    archive.restore(tmp_path / "a", tmp_path / "rebuilt.db")
    writer = Editor(only())
    _, file = edition(tmp_path, [NEW_YEAR, ALONE, STORM], writer, "rebuilt.db")
    assert ids(file) == ids(first) and writer.usage is None and leftovers(file)["pairs"][0]["earlier_run"]


def test_a_no_is_asked_again_once_the_question_has_changed(tmp_path, monkeypatch):
    edition(tmp_path, [MEETING, GIFTS], Editor(only()))
    monkeypatch.setattr(same_event, "QUESTION", "another wording")
    _, file = edition(tmp_path, [MEETING, GIFTS], Editor())
    assert tags(file) == ["gifts+meeting"]
