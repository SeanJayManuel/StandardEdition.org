"""Balanced weights, rating inputs, the fact check, edition files and story threads."""

import json

import pytest

from standardedition import archive, config, rubric, threads
from standardedition.db import Article, Story, connect, editions, load_edition, load_extra
from standardedition.edition import FORMAT, Edition
from standardedition.pipeline import main as pipeline_main
from standardedition.rewrite import Draft, check_facts, numbers
from standardedition.sources import lean_from_ratings, load_sources

SOURCES = load_sources(config.FIXTURE_SOURCES_PATH)


# ---------------------------------------------------------------- balance and ratings

def write_sources(tmp_path, body):
    p = tmp_path / "s.yaml"
    p.write_text("sources:\n" + body)
    return load_sources(p)


def test_each_side_counts_equally_toward_coverage(tmp_path):
    s = write_sources(tmp_path, "".join(
        f"  - {{id: l{i}, name: L{i}, url: x, lean: left, type: national}}\n" for i in range(4)) +
        "  - {id: c, name: C, url: x, lean: center, type: national}\n"
        "  - {id: r, name: R, url: x, lean: right, type: national}\n")
    assert s["l0"].weight == 0.5 and s["c"].weight == 2.0 and s["r"].weight == 2.0
    # All four left outlets together count the same as the one center outlet.
    four_left = rubric.score([s["l0"], s["l1"], s["l2"], s["l3"]])
    one_center = rubric.score([s["c"]])
    assert four_left.coverage == one_center.coverage


def test_balanced_list_weights_are_one():
    assert all(s.weight == 1.0 for s in SOURCES.values())


def test_lean_from_several_ratings():
    assert lean_from_ratings({"a": "lean left", "b": "left"}) == "left"
    assert lean_from_ratings({"a": "lean left", "b": "center", "c": "lean right"}) == "center"
    assert lean_from_ratings({"a": "lean right", "b": "center"}) == "right"


def test_ratings_override_starting_label(tmp_path):
    s = write_sources(tmp_path, "  - {id: x, name: X, url: x, lean: left, type: national, "
                                "ratings: {raterA: center, raterB: lean right}}\n")
    assert s["x"].lean == "right" and s["x"].ratings == {"raterA": "center", "raterB": "lean right"}


def test_a_rating_can_carry_its_page_and_the_day_it_was_checked(tmp_path):
    s = write_sources(tmp_path, "  - {id: x, name: X, url: x, lean: center, type: national, ratings: {"
                                "AllSides: {label: Lean Left, url: 'https://example.test/x', checked: 2026-11-15}, "
                                "raterB: left}}\n")
    assert s["x"].lean == "left" and s["x"].ratings == {"AllSides": "Lean Left", "raterB": "left"}
    assert s["x"].rating_sources == {"AllSides": {"url": "https://example.test/x", "checked": "2026-11-15"}}
    assert s["x"].record()["rating_sources"] == s["x"].rating_sources


@pytest.mark.parametrize("rating, missing", [
    ("{label: center, checked: 2026-11-15}", "rating page"),
    ("{label: center, url: 'http://example.test/x', checked: 2026-11-15}", "rating page"),
    ("{label: center, url: 'https://example.test/x'}", "date it was checked"),
    ("{label: center, url: 'https://example.test/x', checked: last week}", "date it was checked"),
])
def test_a_cited_rating_needs_its_page_and_a_real_date(tmp_path, rating, missing):
    with pytest.raises(ValueError, match=missing):
        write_sources(tmp_path, f"  - {{id: x, name: X, url: x, type: national, ratings: {{r: {rating}}}}}\n")


def test_bad_rating_label_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        write_sources(tmp_path, "  - {id: x, name: X, url: x, type: national, ratings: {r: far-left}}\n")


# ---------------------------------------------------------------- fact check

ARTS = [Article("capital-wire", "u1", "Westmark adds 14,200 jobs in October",
                "Unemployment held at 4.1% on 2026-11-03.", "2026-11-04T12:00:00+00:00")]


def draft(bullets, headline="Westmark adds 14,200 jobs", nxt=None):
    return Draft(headline, list(bullets), nxt, "economy", "us-state", "test")


def test_numbers_are_normalized():
    assert numbers("14,200 jobs at 4.1%, on November 3") == {"14200", "4.1", "11", "3"}
    assert "5" not in numbers("officials may decide")


def test_bullet_with_unsourced_number_is_dropped():
    d = check_facts(draft(["Unemployment held at 4.1%.", "Wages rose 3.2%."]), ARTS, SOURCES)
    assert d.bullets == ["Unemployment held at 4.1%."]
    assert d.checks["dropped"][0]["text"] == "Wages rose 3.2%."
    assert "3.2" in d.checks["dropped"][0]["reason"]


def test_model_check_can_drop_bullets():
    class FakeWriter:
        checks_facts = True
        def complete(self, system, messages, max_tokens=800):
            return '[{"n": 1, "supported": true}, {"n": 2, "supported": false, "reason": "not in any article"}, {"n": 3, "supported": true}]'
    d = check_facts(draft(["Unemployment held at 4.1%.", "Economists expected more."]), ARTS, SOURCES, FakeWriter())
    assert d.bullets == ["Unemployment held at 4.1%."] and d.checks["method"] == "numbers+model"


def test_failed_model_check_is_logged_not_fatal():
    class Broken:
        checks_facts = True
        def complete(self, *a, **k):
            raise TimeoutError
    d = check_facts(draft(["Unemployment held at 4.1%."]), ARTS, SOURCES, Broken())
    assert d.bullets and "model check failed" in d.checks["method"]


def test_demo_edition_logs_the_caught_bullet(tmp_path):
    db = tmp_path / "t.db"
    pipeline_main(["run", "--fixtures", "--mock-llm", "--date", "2026-11-04", "--db", str(db)])
    water = [s for s in load_edition(connect(db), "2026-11-04") if "Selby" in s.headline][0]
    assert all("400,000" not in b for b in water.bullets)
    assert water.checks["dropped"][0]["text"].startswith("The basin supplies water")


# ---------------------------------------------------------------- edition files

def test_edition_file_round_trip(tmp_path):
    db, arch = tmp_path / "a.db", tmp_path / "archive"
    pipeline_main(["run", "--fixtures", "--mock-llm", "--date", "2026-11-04", "--db", str(db), "--archive", str(arch)])
    data = json.loads((arch / "2026-11-04.json").read_text())
    assert data["rubric"]["version"] == rubric.VERSION
    assert len(data["stories"]) == 17 and len(data["articles"]) == 51
    assert all("score" in s and "checks" in s for s in data["stories"])

    restored = tmp_path / "restored.db"
    assert archive.restore(arch, restored) == 1
    a = load_edition(connect(db), "2026-11-04")
    b = load_edition(connect(restored), "2026-11-04")
    def fields(s):
        return (s.id, s.headline, s.bullets, s.whats_next, s.topic, s.region, s.written_by, s.checks,
                s.thread_id, s.day, sorted(x.url for x in s.articles))
    assert [fields(s) for s in a] == [fields(s) for s in b]
    assert load_extra(connect(restored), "2026-11-04", "markets") == data["markets"]


def test_restore_keeps_ids_after_an_earlier_edition_shrinks(tmp_path):
    """Feed guids and #story-N links must not move when the nightly job
    rebuilds the database."""
    db, arch = tmp_path / "a.db", tmp_path / "archive"
    for day in ("2026-11-03", "2026-11-04"):
        pipeline_main(["run", "--fixtures", "--mock-llm", "--date", day, "--db", str(db), "--archive", str(arch)])
    first = arch / "2026-11-03.json"
    data = json.loads(first.read_text())
    data["stories"] = data["stories"][:1]
    first.write_text(json.dumps(data))
    archive.restore(arch, tmp_path / "restored.db")
    a = load_edition(connect(db), "2026-11-04")
    b = load_edition(connect(tmp_path / "restored.db"), "2026-11-04")
    assert a and [s.id for s in a] == [s.id for s in b]


def test_edition_files_from_a_newer_format_are_refused(tmp_path):
    arch = tmp_path / "archive"
    arch.mkdir()
    (arch / "2026-11-04.json").write_text(json.dumps({"format": FORMAT + 1, "edition": "2026-11-04"}))
    with pytest.raises(ValueError, match="format"):
        archive.restore(arch, tmp_path / "r.db")


def test_old_edition_files_without_ids_still_restore(tmp_path):
    db, arch = tmp_path / "a.db", tmp_path / "archive"
    pipeline_main(["run", "--fixtures", "--mock-llm", "--date", "2026-11-04", "--db", str(db), "--archive", str(arch)])
    f = arch / "2026-11-04.json"
    data = json.loads(f.read_text())
    data["format"] = 1
    for s in data["stories"]:
        del s["id"]
    f.write_text(json.dumps(data))
    archive.restore(arch, tmp_path / "r.db")
    assert len(load_edition(connect(tmp_path / "r.db"), "2026-11-04")) == 17


# ---------------------------------------------------------------- threads

def test_developing_story_continues_across_days(tmp_path):
    db = tmp_path / "t.db"
    pipeline_main(["run", "--fixtures", "--mock-llm", "--date", "2026-11-04", "--db", str(db)])
    conn = connect(db)
    day1 = load_edition(conn, "2026-11-04")
    voter = next(s for s in day1 if "voter ID" in s.headline)

    follow_up = Story("2026-11-05", "Westmark appeals ruling that blocked voter ID rule", ["x"], None,
                      "courts", "us-state", "test",
                      articles=[Article("capital-wire", "https://example.com/new", "Westmark appeals voter ID ruling",
                                        "The secretary of state appealed Judge Alma Reyes's voter ID ruling.",
                                        "2026-11-05T12:00:00+00:00")])
    unrelated = Story("2026-11-05", "Port of Kessland reopens after strike", ["y"], None, "world", "world", "test",
                      articles=[Article("global-report", "https://example.com/port", "Kessland port reopens",
                                        "Dockworkers ended a strike.", "2026-11-05T12:00:00+00:00")])
    assert threads.link(conn, "2026-11-05", [follow_up, unrelated], config.THREAD_SIMILARITY) == 1
    assert follow_up.day == 2 and follow_up.thread_id == voter.thread_id
    assert unrelated.day == 1 and unrelated.thread_id == "2026-11-05-2"


def test_related_stories_share_a_subject_not_a_category():
    def told(id, headline, bullet, source="capital-wire"):
        return Story("2026-11-05", headline, [bullet], None, "government", "us-national", "test", id=id,
                     articles=[Article(source, f"https://example.com/{id}", headline, "", "2026-11-05T12:00:00+00:00")])

    stories = [
        told(1, "Congress passes chip export controls", "The bill limits exports of advanced chips to China."),
        told(2, "China objects to chip export controls", "Beijing said it would answer the limits on chips."),
        told(3, "Senator resigns before term ends", "Her successor takes office in January."),
    ]
    assert threads.related(stories, SOURCES) == {1: [2], 2: [1], 3: []}
    assert threads.related(stories[:1], SOURCES) == {1: []}
    page = Edition("2026-11-05", stories, SOURCES).page_data("https://example.org")
    assert [s["related"] for s in page["stories"]] == [[2], [1], []]
    # Legal boilerplate looks alike, so two stories only official sources told aren't linked.
    for s, source in zip(stories, ["westmark-legislature", "rules-register"]):
        s.articles[0].source_id = source
    assert threads.related(stories, SOURCES) == {1: [], 2: [], 3: []}


# ---------------------------------------------------------------- market ticker

from standardedition import markets


def test_fred_parsing_skips_missing_days():
    data = {"observations": [{"date": "2026-11-03", "value": "6812.40"}, {"date": "2026-11-02", "value": "."},
                             {"date": "2026-10-31", "value": "6783.91"}]}
    assert markets.parse_fred(data) == [("2026-11-03", 6812.40), ("2026-10-31", 6783.91)]


def test_ticker_changes_percent_and_points():
    idx = markets.summarize({"id": "SP500", "label": "S&P 500", "kind": "index"}, [("d2", 110.0), ("d1", 100.0)])
    rate = markets.summarize({"id": "DGS10", "label": "10-yr", "kind": "rate"}, [("d2", 4.08), ("d1", 4.11)])
    assert idx["change"] == 10.0 and rate["change"] == -0.03
    assert idx["source_url"] == "https://fred.stlouisfed.org/series/SP500"


def test_ticker_without_key_is_skipped_not_fatal(monkeypatch):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    items, problems = markets.fetch(markets.load_series())
    assert items == [] and "FRED_API_KEY" in problems[0]


def test_demo_edition_has_ticker(tmp_path):
    db = tmp_path / "t.db"
    pipeline_main(["run", "--fixtures", "--mock-llm", "--date", "2026-11-04", "--db", str(db)])
    ticker = load_extra(connect(db), "2026-11-04", "markets")
    assert len(ticker) == len(markets.load_series()) and "SP500" not in [t["id"] for t in ticker]
