"""Who owns each outlet: cited, shown as a fact, and never part of a score."""

import json
import shutil
from dataclasses import replace

import pytest

from standardedition import config, db, render, research, rubric
from standardedition.edition import Edition, restore, sources_from_records
from standardedition.export_static import main as export_main
from standardedition.pipeline import main as pipeline_main
from standardedition.sources import load_sources

from .test_published_site import BASE, DATE, jsdom, open_page, with_data
from .test_published_site import edition as page_data

SOURCES = load_sources(config.FIXTURE_SOURCES_PATH)
SHARED = "have the same owner, Meridian Press Group."


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("ownership")
    pipeline_main(["run", "--fixtures", "--mock-llm", "--date", DATE, "--db", str(tmp / "t.db"), "--archive", str(tmp / "archive")])
    export_main(["--out", str(tmp / "site"), "--db", str(tmp / "t.db"), "--sample", "--archive", str(tmp / "archive"), "--base-url", BASE])
    return tmp / "site"


def story_with(data, *ids, without=()):
    """A story these outlets all ran and the others didn't."""
    return next(s for s in data["stories"] if set(ids) <= {a["source_id"] for a in s["articles"]}
                and not set(without) & {a["source_id"] for a in s["articles"]})


# ---------------------------------------------------------------- the source list

def write_owner(tmp_path, owner):
    p = tmp_path / "s.yaml"
    p.write_text(f"sources:\n  - {{id: x, name: X, url: x, lean: left, type: national, owner: {owner}}}\n")
    return load_sources(p)["x"]


def test_an_owner_carries_its_page_and_the_day_it_was_checked(tmp_path):
    src = write_owner(tmp_path, "{name: Example Media, url: 'https://example.test/about', checked: 2026-11-01}")
    assert src.owner == {"name": "Example Media", "url": "https://example.test/about", "checked": "2026-11-01"}
    assert src.record()["owner"] == src.owner
    assert src.lean == "left" and src.weight == write_owner(tmp_path, "null").weight


@pytest.mark.parametrize("owner, missing", [
    ("{name: M, checked: 2026-11-01}", "page that names the owner"),
    ("{name: M, url: 'http://example.test/x', checked: 2026-11-01}", "page that names the owner"),
    ("{name: M, url: 'https://example.test/x'}", "date it was checked"),
    ("{name: M, url: 'https://example.test/x', checked: last week}", "date it was checked"),
    ("{url: 'https://example.test/x', checked: 2026-11-01}", "needs a name"),
    ("Example Media", "needs a name"),
])
def test_an_owner_without_evidence_is_rejected(tmp_path, owner, missing):
    with pytest.raises(ValueError, match=missing):
        write_owner(tmp_path, owner)


def test_an_official_source_has_no_owner(tmp_path):
    p = tmp_path / "s.yaml"
    p.write_text("sources:\n  - {id: x, name: X, url: x, type: primary, owner: {name: M, url: 'https://e.test/x', checked: 2026-11-01}}\n")
    with pytest.raises(ValueError, match="not official sources"):
        load_sources(p)


def test_the_published_list_cites_every_owner_it_names():
    outlets = {sid: s for sid, s in load_sources(config.SOURCES_PATH).items() if s.type != "primary"}
    assert all(s.owner is None or set(s.owner) == {"name", "url", "checked"} for s in outlets.values())
    # One spelling, or the story page can't tell that they share an owner.
    assert outlets["the-hill"].owner["name"] == outlets["newsnation"].owner["name"]


def test_ownership_never_changes_a_score():
    unowned = {sid: replace(s, owner=None) for sid, s in SOURCES.items()}
    ids = ["capital-wire", "national-courier", "liberty-daily"]
    assert rubric.score([SOURCES[i] for i in ids]).to_dict() == rubric.score([unowned[i] for i in ids]).to_dict()


# ---------------------------------------------------------------- editions

def test_an_edition_keeps_the_owners_recorded_that_day(built, tmp_path):
    file = json.loads((built / "archive" / f"{DATE}.json").read_text())
    assert file["sources"]["capital-wire"]["owner"]["name"] == "Meridian Press Group"
    restore(built / "archive", tmp_path / "r.db")
    changed = {sid: replace(s, owner=None) for sid, s in SOURCES.items()}
    assert Edition.load(db.connect(tmp_path / "r.db"), changed).sources["capital-wire"].owner["name"] == "Meridian Press Group"


def test_an_edition_with_no_saved_source_list_gets_no_owners(built, tmp_path):
    (tmp_path / "archive").mkdir()
    file = json.loads((built / "archive" / f"{DATE}.json").read_text())
    del file["sources"]
    (tmp_path / "archive" / f"{DATE}.json").write_text(json.dumps(file))
    restore(tmp_path / "archive", tmp_path / "r.db")
    conn = db.connect(tmp_path / "r.db")
    assert all(s.owner is None for s in Edition.load(conn, SOURCES).sources.values())
    assert all(s["owner"] is None for s in research.build(conn, SOURCES)["editions"][DATE]["sources"].values())


def test_sources_saved_before_owners_still_load():
    record = {"name": "Old Outlet", "lean": "left", "type": "national", "role": None, "weight": 1.0, "ratings": {}}
    assert sources_from_records({"old": record})["old"].owner is None


# ---------------------------------------------------------------- the page

@jsdom
def test_outlets_tab_shows_each_owner_with_its_page(built):
    page = open_page(built, f"{BASE}/#outlets")
    rows = {r["name"]: r for r in page["outlets"]}
    assert page["errors"] == [] and page["ownerNote"] is True
    assert rows["Capital Wire"]["owner"] == "Owner: Meridian Press Group"
    assert rows["Capital Wire"]["checked"] == "Owner checked Nov 1, 2026"
    assert rows["Capital Wire"]["link"] == "https://example.org/owners/capital-wire"
    assert rows["Global Report"]["owner"] is None and rows["Global Report"]["checked"] is None  # not confirmed, so nothing is claimed


@jsdom
def test_outlets_tab_lists_unrated_outlets_too(tmp_path, built):
    sources = page_data(built)["sources"]
    sources["global-report"] = {**sources["global-report"], "lean": "unrated"}
    page = open_page(with_data(built, tmp_path, sources=sources), f"{BASE}/#outlets")
    row = next(r for r in page["outlets"] if r["name"] == "Global Report")
    assert page["errors"] == [] and row["group"] == "Unrated"
    assert not any("only its side" in label for label in row["labels"])


@jsdom
def test_a_story_says_when_its_outlets_share_an_owner(built):
    data = page_data(built)
    both = story_with(data, "capital-wire", "national-courier")
    page = open_page(built, f"{BASE}/#story-{both['id']}")
    assert page["errors"] == [] and len(page["sharedOwners"]) == 1
    assert page["sharedOwners"][0].endswith(SHARED)
    assert "Capital Wire" in page["sharedOwners"][0] and "National Courier" in page["sharedOwners"][0]
    assert page["storyOwners"].count("Owner: Meridian Press Group") == 2

    one = story_with(data, "capital-wire", without=["national-courier"])
    assert open_page(built, f"{BASE}/#story-{one['id']}")["sharedOwners"] == []

    # Turning one of the two off leaves one outlet, so there's nothing shared to report.
    off = open_page(built, f"{BASE}/?exclude=national-courier#story-{both['id']}")
    assert off["errors"] == [] and off["sharedOwners"] == []


@jsdom
def test_two_reports_from_one_outlet_are_not_a_shared_owner(tmp_path, built):
    data = page_data(built)
    one = story_with(data, "capital-wire", without=["national-courier"])
    article = next(a for a in one["articles"] if a["source_id"] == "capital-wire")
    one["articles"].append({**article, "url": article["url"] + "-update"})
    page = open_page(with_data(built, tmp_path, stories=data["stories"]), f"{BASE}/#story-{one['id']}")
    assert page["errors"] == [] and page["storyOwners"].count("Owner: Meridian Press Group") == 2
    assert page["sharedOwners"] == []


@jsdom
def test_an_edition_from_before_owners_shows_none(tmp_path, built):
    data = page_data(built)
    old = {sid: {k: v for k, v in s.items() if k != "owner"} for sid, s in data["sources"].items()}
    both = story_with(data, "capital-wire", "national-courier")
    page = open_page(with_data(built, tmp_path, sources=old), f"{BASE}/#story-{both['id']}")
    assert page["errors"] == [] and page["storyTitle"] == both["headline"]
    assert page["ownerNote"] is False and page["storyOwners"] == [] and page["sharedOwners"] == []
    assert page["outlets"] and all(r["owner"] is None for r in page["outlets"])


@jsdom
def test_an_unrated_outlet_shows_its_owner_on_a_story(tmp_path, built):
    data = page_data(built)
    one = story_with(data, "capital-wire", without=["national-courier"])
    data["sources"]["capital-wire"]["lean"] = "unrated"
    page = open_page(with_data(built, tmp_path, sources=data["sources"]), f"{BASE}/#story-{one['id']}")
    assert page["errors"] == [] and "Owner: Meridian Press Group" in page["storyOwners"]


@jsdom
@pytest.mark.parametrize("then", ["Old Meridian", None])
def test_a_past_story_shows_that_days_owners_and_never_todays(tmp_path, built, then):
    """Both outlets have today's owner on today's list, whatever the older edition recorded."""
    copy = shutil.copytree(built, tmp_path / "site")
    index, day, pair = json.loads((copy / "research.json").read_text()), "2026-01-02", ("capital-wire", "national-courier")
    past = next(s for s in index["stories"] if set(pair) <= {a["source_id"] for a in s["articles"]})
    sources = {sid: {**s, "owner": then and {"name": then, "url": "https://example.org/then", "checked": "2026-01-01"}}
               for sid, s in index["editions"][DATE]["sources"].items() if sid in pair}
    index["days"].append(day)
    index["editions"][day] = {**index["editions"][DATE], "sources": sources}
    index["stories"].append({**past, "id": 9001, "key": f"{day}-9001", "date": day,
                             "articles": [a for a in past["articles"] if a["source_id"] in pair]})
    (copy / "research.json").write_text(json.dumps(index))
    page = open_page(copy, f"{BASE}/#story-9001")
    assert page["errors"] == [] and page["storyTitle"] == past["headline"] and "January 2, 2026" in page["storyNote"]
    assert set(page["storyOwners"]) == ({f"Owner: {then}"} if then else set())
    assert len(page["sharedOwners"]) == (1 if then else 0) and "Meridian Press Group" not in str(page["sharedOwners"])


# ---------------------------------------------------------------- permanent pages

def snapshot(owner_a=None, owner_b=None):
    outlet = {"lean": "left", "type": "national"}
    return {
        "edition": "2025-01-02", "feeds_down": [],
        "sources": {"a": {**outlet, "name": "Outlet <A>", **owner_a} if owner_a else {**outlet, "name": "Outlet <A>"},
                    "b": {**outlet, "name": "Outlet B", **owner_b} if owner_b else {**outlet, "name": "Outlet B"}},
        "articles": [{"source_id": s, "url": f"https://example.org/{s}{n}", "title": f"Report {s}{n}"} for s, n in (("a", 1), ("a", 2), ("b", 1))],
        "stories": [{"id": 7, "headline": "A story", "bullets": ["A fact."], "written_by": "test-model",
                     "articles": ["https://example.org/a1", "https://example.org/a2", "https://example.org/b1"]}],
    }


def owned(name, url="https://example.org/owner"):
    return {"owner": {"name": name, "url": url, "checked": "2025-01-01"}}


def permanent(snap):
    return render.render_archived_story(snap, snap["stories"][0], "https://news.example")


def test_permanent_story_says_when_outlets_share_an_owner():
    page = permanent(snapshot(owned("One & Co"), owned("One & Co")))
    assert 'Outlet &lt;A&gt; and Outlet B have the same owner, <a href="https://example.org/owner" rel="noopener">One &amp; Co</a>.' in page
    assert page.count("Owner: ") == 3


def test_permanent_story_claims_no_shared_owner_without_one():
    assert "same owner" not in permanent(snapshot(owned("One"), owned("Two")))
    assert "same owner" not in permanent(snapshot(owned("One")))  # two reports, one outlet


def test_permanent_story_from_before_owners_still_renders():
    page = permanent(snapshot())
    assert "Report b1" in page and "Owner: " not in page and "same owner" not in page


def test_permanent_story_never_links_an_unsafe_owner_address():
    assert "javascript:" not in permanent(snapshot(owned("One", "javascript:bad()"), owned("One", "javascript:bad()")))


def test_the_first_published_edition_still_renders():
    snap = json.loads((config.ROOT / "archive" / "2026-11-13.json").read_text())
    assert all(snap["stories"][0]["headline"] and "Owner: " not in render.render_archived_story(snap, s, BASE) for s in snap["stories"])
