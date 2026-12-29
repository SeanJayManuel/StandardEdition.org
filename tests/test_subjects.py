"""One event can't fill the front page. Each big subject gets one place."""

import json

from standardedition.db import Article, Story
from standardedition.subjects import subjects
from tests.core import run_core, select
from tests.test_published_site import BASE, edition, jsdom, open_page, site, with_data  # noqa: F401


def told(id, headline, bullet="", titles=()):
    return Story("2026-11-05", headline, [bullet or f"Officials said {headline}."], None, "world", "world", "test", id=id,
                 articles=[Article("capital-wire", f"https://example.com/{id}/{n}", t, "", "2026-11-05T12:00:00+00:00")
                           for n, t in enumerate(titles or [headline])])


def test_a_name_four_stories_share_is_a_big_subject():
    stories = [told(1, "Jets strike Kessland port"), told(2, "Senate debates Kessland strikes"), told(3, "Allies condemn Kessland strikes"),
               told(4, "Envoy defends the attack", titles=["Envoy defends Kessland strikes", "Kessland attack defended", "Envoy speaks"]),
               told(5, "Storm closes schools", "Schools closed far from Kessland.")]
    assert subjects(stories) == {1: ["Kessland"], 2: ["Kessland"], 3: ["Kessland"], 4: ["Kessland"], 5: []}
    assert not any(subjects(stories[:3]).values())


def test_people_of_a_place_count_as_the_place_and_names_keep_both_words():
    stories = [told(1, "Jets hit Cuba"), told(2, "Leaders of Cuba respond"), told(3, "Two Cuban ports close"), told(4, "Many Cubans protest")]
    assert set(map(tuple, subjects(stories).values())) == {("Cuba",)}
    stories = [told(n, f"{what} in Hong Kong") for n, what in enumerate(["Fire", "Vote", "Trial", "Flood"], 1)]
    assert set(map(tuple, subjects(stories).values())) == {("Hong Kong",)}


def test_a_longer_form_used_once_is_not_the_name():
    stories = [told(1, "Jets strike Kessland", "Officials at the Kessland Port Office said so."), told(2, "Allies of Kessland meet"),
               told(3, "Aid reaches Kessland", "Aid came from the Kessland Relief Fund."), told(4, "Trade with Kessland stops")]
    assert set(map(tuple, subjects(stories).values())) == {("Kessland",)}


def test_names_that_run_through_unrelated_stories_are_not_subjects():
    for name in ("Trump", "Congress", "California", "New Mexico", "Christmas"):
        stories = [told(n, f"{what} by {name}") for n, what in enumerate(["Fire", "Vote", "Trial", "Flood"], 1)]
        assert not any(subjects(stories).values()), name


def flooded(site) -> list[dict]:  # noqa: F811
    """The sample edition, with its three best stories and every one-sided one on one subject."""
    data = edition(site)
    chosen = select(data)
    ids = [x["id"] for x in chosen["items"] if x["lane"] == "main"][:3] + [x["id"] for x in chosen["items"] if x["lane"] == "blindspot"]
    for s in data["stories"]:
        s["subjects"] = ["Kessland"] if s["id"] in ids else []
    return data["stories"]


def test_a_subject_gets_one_place_and_the_next_stories_move_up(site):  # noqa: F811
    data = edition(site) | {"stories": flooded(site)}
    everything, spotlight = run_core(data, queries=["", "spotlight=1"])["selections"]
    main = [x["id"] for x in everything["items"] if x["lane"] == "main"]
    assert [x["id"] for x in spotlight["items"]] == [main[0], *main[3:7]]
    before = select(edition(site))
    assert everything["order"] == before["order"] and everything["rss"] == before["rss"]  # nothing else moves


@jsdom
def test_the_front_page_lists_a_subjects_other_stories_under_one(tmp_path, site):  # noqa: F811
    stories = flooded(site)
    about = [s["id"] for s in stories if s["subjects"]]
    page = open_page(with_data(site, tmp_path, stories=stories), f"{BASE}/")
    assert page["errors"] == [] and page["spotlight"] == 5 and page["oneSide"] == []
    more, = page["moreOn"]
    assert more["label"] == f"{len(about) - 1} more stories on Kessland" and not more["open"]
    assert {int(href.removeprefix("#story-")) for href in more["links"]} < set(about) and len(more["links"]) == len(about) - 1


@jsdom
def test_the_top_scale_counts_everyone_who_covered_the_subject(tmp_path, site):  # noqa: F811
    """One part of a big subject may have one left outlet when many covered the rest."""
    data, stories = edition(site), flooded(site)
    def outlets(chosen, lean):
        return len({a["source_id"] for s in chosen for a in s["articles"]
                    if data["sources"][a["source_id"]]["lean"] == lean and data["sources"][a["source_id"]]["type"] != "primary"})
    about = [s for s in stories if s["subjects"]]
    lead = next(s for s in about if s["id"] == select(data)["items"][0]["id"])
    page = open_page(with_data(site, tmp_path, stories=stories), f"{BASE}/")
    assert page["errors"] == [] and page["subjectCoverage"] == [f"Coverage of all {len(about)} stories on Kessland"]
    assert page["leadCounts"] == [f"{side.capitalize()}: {outlets(about, side)}" for side in ("left", "center", "right")]
    own = ", ".join(f"{side} {outlets([lead], side)}" for side in ("left", "center", "right"))
    assert page["leadOwn"] == f"Outlets on this story alone: {own}."
    plain = open_page(site, f"{BASE}/")
    assert plain["subjectCoverage"] == [] and plain["moreOn"] == []


@jsdom
def test_the_one_sided_section_says_what_it_leaves_out(tmp_path, site):  # noqa: F811
    stories = json.loads(json.dumps(flooded(site)))
    one_sided = [x["id"] for x in select(edition(site))["items"] if x["lane"] == "blindspot"]
    for s in stories:  # one of them is about something else
        if s["id"] == one_sided[0]:
            s["subjects"] = []
    page = open_page(with_data(site, tmp_path, stories=stories), f"{BASE}/")
    assert page["oneSide"] == [f"#story-{one_sided[0]}"]
    left = len(one_sided) - 1
    assert (f"{left} more one-sided stor" in page["oneSideNote"] and "Kessland" in page["oneSideNote"]) if left else page["oneSideNote"] is None
