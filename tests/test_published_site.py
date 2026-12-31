"""The path readers actually get: an edition is built, exported to a folder,
and served by the real page script and the real Cloudflare function."""

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from standardedition import config
from standardedition.export_static import main as export_main
from standardedition.pipeline import main as pipeline_main
from standardedition.topics import TOPICS

NODE = shutil.which("node")
BASE = "https://example.org"
DATE = "2026-11-04"

FUNCTION_RUNNER = r"""
import { existsSync, readFileSync } from "fs";
import { join } from "path";
import { pathToFileURL } from "url";
const [fn, site, ...urls] = process.argv.slice(2);
const mod = await import(pathToFileURL(fn).href);
const env = { ASSETS: { fetch: async (u) => {
  const file = join(site, new URL(u).pathname);
  return existsSync(file) ? new Response(readFileSync(file, "utf8")) : new Response("", { status: 404 });
} } };
const out = [];
for (const url of urls) {
  const res = await mod.onRequest({ request: new Request(url), env });
  out.push({ status: res.status, type: res.headers.get("content-type"), body: await res.text() });
}
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def two_days(tmp_path_factory):
    """Two editions, so some of the second day's stories are on Day 2."""
    tmp = tmp_path_factory.mktemp("published")
    db, arch, out = tmp / "t.db", tmp / "archive", tmp / "site"
    for date in ("2026-11-03", DATE):
        pipeline_main(["run", "--fixtures", "--mock-llm", "--date", date, "--db", str(db), "--archive", str(arch)])
    export_main(["--out", str(out), "--db", str(db), "--sample", "--archive", str(arch), "--base-url", BASE])
    return out


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("published")
    db, arch, out = tmp / "t.db", tmp / "archive", tmp / "site"
    pipeline_main(["run", "--fixtures", "--mock-llm", "--date", DATE, "--db", str(db), "--archive", str(arch)])
    export_main(["--out", str(out), "--db", str(db), "--sample", "--archive", str(arch), "--base-url", BASE])
    return out


def edition(site: Path) -> dict:
    return json.loads((site / "edition.json").read_text())


def serve(site: Path, tmp_path: Path, *urls: str) -> list[dict]:
    """Run the unmodified function file, import line included. The .mjs copy
    beside web/core.js is how both node 20 and 22 load it as a module."""
    (tmp_path / "functions").mkdir()
    (tmp_path / "web").mkdir()
    fn = tmp_path / "functions" / "feed.xml.mjs"
    shutil.copy(config.ROOT / "functions" / "feed.xml.js", fn)
    shutil.copy(config.ROOT / "web" / "core.js", tmp_path / "web" / "core.js")
    runner = tmp_path / "runner.mjs"
    runner.write_text(FUNCTION_RUNNER)
    out = subprocess.run([NODE, str(runner), str(fn), str(site), *urls], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def open_page(site: Path, url: str, research: str = "ok", saved: str | None = None) -> dict:
    args = [NODE, str(config.ROOT / "tests" / "page_smoke.cjs"), str(site / "index.html"), url, research]
    out = subprocess.run(args + ([] if saved is None else [saved]), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_export_writes_the_whole_site(site):
    names = {p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file()}
    assert {"index.html", "edition.json", "research.json", f"archive/{DATE}.json"} <= names
    assert {f"feeds/{t}.xml" for t in TOPICS} | {"feeds/blind-spots.xml"} <= names
    assert "feed.xml" not in names  # only with --static-feed


def test_edition_json_carries_what_the_page_needs(site):
    data = edition(site)
    assert data["edition"] == DATE and data["sample"] is True and data["base_url"] == BASE
    assert data["data_url"] == f"{BASE}/archive/{DATE}.json"
    assert data["research_url"] == "research.json" and data["research"] is None
    assert len(data["markets"]) == 4 and len(data["stories"]) == 17
    assert all(s["id"] for s in data["stories"])
    assert json.loads((site / "archive" / f"{DATE}.json").read_text())["stories"][0]["id"] == data["stories"][0]["id"]
    assert set(data["rubric"]) == {"version", "weights", "thresholds", "coverage_cap", "min_outlets", "spotlight",
                                   "blindspot_outlets"}


def test_static_feed_is_opt_in(site, tmp_path):
    db = tmp_path / "t.db"
    pipeline_main(["run", "--fixtures", "--mock-llm", "--date", DATE, "--db", str(db)])
    export_main(["--out", str(tmp_path / "s"), "--db", str(db), "--sample", "--static-feed", "--archive", str(tmp_path / "none")])
    ET.parse(tmp_path / "s" / "feed.xml")


def test_inline_research_embeds_the_index(site, tmp_path):
    db = tmp_path / "t.db"
    pipeline_main(["run", "--fixtures", "--mock-llm", "--date", DATE, "--db", str(db)])
    export_main(["--out", str(tmp_path / "s"), "--db", str(db), "--sample", "--inline-research", "--archive", str(tmp_path / "none")])
    assert len(edition(tmp_path / "s")["research"]["stories"]) == 17


def test_export_needs_an_edition(tmp_path):
    with pytest.raises(SystemExit, match="No editions yet"):
        export_main(["--out", str(tmp_path / "s"), "--db", str(tmp_path / "empty.db")])


def test_topic_feeds_only_hold_their_topic(site):
    data = edition(site)
    ids = {s["id"]: s["topic"] for s in data["stories"]}
    seen = 0
    for topic, label in TOPICS.items():
        for item in ET.parse(site / "feeds" / f"{topic}.xml").getroot().iter("item"):
            seen += 1
            assert item.findtext("category") == label
            assert ids[int(item.findtext("guid").rsplit("-", 1)[1])] == topic
    assert seen


def test_function_serves_custom_feeds_from_the_export(site, tmp_path):
    default, custom = serve(site, tmp_path, f"{BASE}/feed.xml", f"{BASE}/feed.xml?topics=government&threshold=strict")
    assert default["status"] == 200 and default["type"].startswith("application/rss+xml")
    all_items = ET.fromstring(default["body"]).findall("./channel/item")
    some_items = ET.fromstring(custom["body"]).findall("./channel/item")
    assert 0 < len(some_items) < len(all_items)
    assert all(i.findtext("category") == TOPICS["government"] for i in some_items)


def test_old_topic_names_keep_their_feed_narrow(site, tmp_path):
    full, old, new, mixed = serve(site, tmp_path, f"{BASE}/feed.xml", f"{BASE}/feed.xml?topics=courts",
                                  f"{BASE}/feed.xml?topics=government", f"{BASE}/feed.xml?topics=courts,congress,economy")
    assert old["body"] == new["body"]
    assert old["body"] != full["body"]
    labels = {i.findtext("category") for i in ET.fromstring(mixed["body"]).findall("./channel/item")}
    assert labels == {TOPICS["government"], TOPICS["economy"]}


def test_function_reports_a_missing_edition(tmp_path):
    assert serve(tmp_path / "nothing", tmp_path, f"{BASE}/feed.xml")[0]["status"] == 503


jsdom = pytest.mark.skipif(not (config.ROOT / "node_modules" / "jsdom").exists(), reason="needs `npm install`")


@jsdom
def test_page_renders_the_edition(site):
    page = open_page(site, f"{BASE}/")
    assert page["errors"] == []
    assert page["lede"] == "Today’s stories" and page["ledeHidden"] and page["spotlight"] == 5
    assert len(page["closes"]) == 4 and page["closesView"] == "view-today" and page["dataLink"]
    assert "uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis." in page["fredNotice"]
    assert page["feedUrl"] == f"{BASE}/feed.xml?threshold=strict"


def test_category_names_are_title_case():
    words = [w for name in TOPICS.values() for w in name.split() if w != "&"]
    assert words and all(w[0].isupper() for w in words)


def test_sample_note_sits_in_a_landmark(site):
    html = (site / "index.html").read_text()
    assert html.index('<header class="masthead">') < html.index('id="sample-note"') < html.index("</header>")


@jsdom
def test_headings_and_names_read_in_order(site):
    page = open_page(site, f"{BASE}/")
    assert page["leadHeading"] == "H2" and page["themePressed"] is None
    assert page["themeColor"] and page["allSummary"].count(" backed by a government record.") == 1
    assert all(link.startswith("#topic-") for link in page["topicLinks"]) and page["topicLinks"]
    assert all(" " in name for name in page["topicNames"])
    # Direction is a word in the text itself, not only a color or a symbol.
    assert all(re.search(r" (unchanged|(up|down) [\d.]+( pt|%))( as of |$)", close) for close in page["closes"])


@jsdom
def test_a_topic_link_opens_its_place_in_all_stories(site):
    topic = open_page(site, f"{BASE}/")["topicLinks"][0]
    page = open_page(site, f"{BASE}/{topic}")
    assert page["errors"] == [] and page["scrolledTo"] == topic[1:] and not page["scrolledToHidden"]


@jsdom
def test_a_research_search_can_be_shared(site):
    page = open_page(site, f"{BASE}/#research?lookup=water&q=river&uncovered=1")
    assert page["errors"] == [] and page["researchLookup"] == "water"
    assert page["researchQuery"] == "river" and page["researchUncovered"] is True
    assert page["address"].endswith("#research?lookup=water&q=river&uncovered=1")
    assert page["recCount"].endswith(" edition.") or page["recCount"].endswith(" editions.")


@jsdom
def test_reset_can_be_undone(site):
    page = open_page(site, f"{BASE}/?weights=10,20,30,40")
    assert page["undoOffered"] and page["undoGone"]
    assert page["reset"]["sliders"] != page["undone"]["sliders"] and "weights=" in page["undone"]["feedUrl"]


@jsdom
def test_all_sliders_at_zero_stay_in_place(site):
    page = open_page(site, f"{BASE}/")
    assert page["sliderKept"] and page["allZero"]["sliders"] == [40, 25, 10, 25]


@jsdom
def test_a_settings_link_offers_the_way_back(site):
    replacing = open_page(site, f"{BASE}/?threshold=broad", saved="threshold=strict")
    assert any(n.startswith("This link replaced the settings") for n in replacing["notices"])
    same = open_page(site, f"{BASE}/?threshold=strict", saved="threshold=strict")
    fresh = open_page(site, f"{BASE}/?threshold=broad")
    assert not any("replaced" in n for n in same["notices"] + fresh["notices"])


@jsdom
def test_feed_links_open_the_visible_story(site):
    top = open_page(site, f"{BASE}/")["anchors"]
    assert top
    page = open_page(site, f"{BASE}/#{top[0]}")
    assert page["errors"] == [] and page["duplicates"] == []
    assert page["storyTitle"] and page["storyScore"] and page["storyTitle"] in page["title"]
    assert page["sideColumns"] == ["Left", "Center", "Right"]


@jsdom
def test_page_keeps_an_old_topic_filter(site):
    page = open_page(site, f"{BASE}/?topics=courts")
    assert page["errors"] == [] and "topics=government" in page["feedUrl"]


def test_how_it_works_links_the_challenge_forms(site):
    page = (site / "index.html").read_text()
    assert f'href="{config.REPO_URL}/issues/new/choose"' in page and "__REPO_URL__" not in page


@jsdom
def test_every_setting_is_documented(site):
    page = open_page(site, f"{BASE}/")
    assert page["docs"] == page["settings"]
    readme = (config.ROOT / "README.md").read_text()
    assert all(f"| `{name}` |" in readme for name in page["settings"])


@jsdom
def test_a_reader_can_see_each_story_left_out_and_why(site):
    page = open_page(site, f"{BASE}/?topics=economy")
    assert page["errors"] == []
    seen = page["loaded"]
    total = len(edition(site)["stories"])
    assert 0 < len(seen["leftOut"]) < total
    assert seen["leftOutSummary"] == f"See the {len(seen['leftOut'])} stories left out, and why"
    assert seen["leftOutAllSummary"] == seen["leftOutSummary"]
    assert f"{len(seen['leftOut'])} stories left out by your settings" in seen["showing"]
    assert seen["leftOutGroups"][0].startswith("Outside your categories (")
    assert all(row["headline"] and row["why"] and row["bullets"] and row["sources"] for row in seen["leftOut"])
    assert all("isn't one you chose" in row["why"] for row in seen["leftOut"])
    assert page["anchoredLeftOut"] == 0 and page["duplicates"] == []


@jsdom
def test_left_out_stories_follow_headlines_only(site):
    seen = open_page(site, f"{BASE}/?topics=economy&length=headlines")["loaded"]
    assert seen["leftOut"] and not any(row["bullets"] for row in seen["leftOut"])


@jsdom
def test_nothing_is_listed_when_nothing_is_left_out(site):
    assert open_page(site, f"{BASE}/?threshold=broad")["loaded"]["leftOutSummary"] is None


@jsdom
def test_custom_weights_change_what_the_page_says(site):
    seen = open_page(site, f"{BASE}/?weights=0,0,0,100")["loaded"]
    assert seen["sublede"].startswith("Ranked by your own weights: ") and "record 100%" in seen["sublede"]
    assert "your own weights" in seen["showing"]
    assert seen["chartLabel"].startswith("Score 1.00 with your weights: ") and seen["chartWidths"] == [100]
    assert "your own weights" in seen["chartNote"] and "published rule" in seen["weightsYours"]
    assert "published weights" in seen["thresholdHint"]
    assert seen["sliders"] == [0, 0, 0, 100] and seen["shares"] == ["0%", "0%", "0%", "100%"]
    assert seen["feedUrl"] == f"{BASE}/feed.xml?weights=0,0,0,100"
    data = edition(site)
    top = next(s for s in data["stories"] if any(data["sources"][a["source_id"]]["role"] == "record" for a in s["articles"]))
    score = open_page(site, f"{BASE}/?weights=0,0,0,100#story-{top['id']}")["storyScore"]
    assert score.startswith("Score 1.00 with your weights: ")
    assert "government record 1.00" in score and score.endswith("Your setting needs 0.40.")


@jsdom
def test_default_weights_say_nothing_new(site):
    page = open_page(site, f"{BASE}/#story-{edition(site)['stories'][0]['id']}")
    seen = page["loaded"]
    assert seen["sublede"] == "" and "weights" not in seen["showing"]
    assert page["storyScore"].startswith("Score ") and "with your weights" not in page["storyScore"]
    assert "weights" not in seen["chartLabel"] and seen["chartNote"] == "" and seen["weightsYours"] is None
    assert "weights" not in seen["thresholdHint"] and seen["sliders"] == [40, 25, 10, 25]
    assert seen["feedUrl"] == f"{BASE}/feed.xml" and seen["recipeLink"] == f"{BASE}/" and seen["recipeNote"] is None


@jsdom
def test_sliders_change_the_address_and_reset_clears_them(site):
    page = open_page(site, f"{BASE}/")
    assert page["errors"] == []
    assert page["slid"]["feedUrl"] == f"{BASE}/feed.xml?threshold=strict&weights=40,25,10,100"
    assert page["slid"]["shares"] == ["23%", "14%", "6%", "57%"]
    assert page["reset"]["feedUrl"] == f"{BASE}/feed.xml" and page["reset"]["sliders"] == [40, 25, 10, 25]
    assert page["allZero"]["feedUrl"] == f"{BASE}/feed.xml"
    assert page["allZero"]["sliders"] == [40, 25, 10, 25]  # nothing to rank by, so the published rule stands


@jsdom
def test_the_page_says_what_weights_cannot_do(site):
    html = (site / "index.html").read_text()
    assert "Weights only re-rank stories that were written" in html and "no weight can bring it back" in html


@jsdom
def test_a_recipe_is_a_named_link(site):
    page = open_page(site, f"{BASE}/")
    named = page["named"]
    assert named["recipeLink"] == f"{BASE}/?threshold=strict&weights=40,25,10,100&recipe=My%20mix"
    assert named["feedUrl"].endswith("&recipe=My%20mix")
    assert "My mix" in named["recipeNote"] and "not Standard Edition" in named["recipeNote"]
    assert page["savedQuery"].endswith("recipe=My%20mix")                     # kept in this browser
    assert page["copyStatus"]                                                 # jsdom has no clipboard, so it selects
    assert page["reset"]["recipeName"] == "" and page["reset"]["recipeNote"] is None
    assert page["fetchedOnLoad"] == 0


@jsdom
def test_opening_a_recipe_link_restores_it(site):
    seen = open_page(site, f"{BASE}/?weights=20,20,10,50&recipe=Paper%20trail")["loaded"]
    assert seen["recipeName"] == "Paper trail" and "Paper trail" in seen["recipeNote"]
    assert seen["sliders"] == [20, 20, 10, 50]


@jsdom
def test_a_recipe_name_is_text_not_markup(site):
    page = open_page(site, f"{BASE}/?recipe=%3Cimg%20src%3Dx%3E")
    assert page["errors"] == [] and "<img src=x>" in page["loaded"]["recipeNote"]


@jsdom
def test_built_in_recipes_are_listed_and_open(site):
    links = open_page(site, f"{BASE}/")["recipes"]
    assert len(links) >= 3 and all(a.startswith("?") and "recipe=" in a and a.endswith("#today") for a in links)
    page = open_page(site, f"{BASE}/{links[1]}")
    assert page["errors"] == [] and page["loaded"]["recipeNote"]


def continuing(site) -> int:
    return next(s["id"] for s in edition(site)["stories"] if s["day"] > 1)


@jsdom
def test_a_developing_story_opens_its_earlier_days(two_days):
    page = open_page(two_days, f"{BASE}/#story-{continuing(two_days)}")
    assert page["errors"] == []
    assert page["earlierButtons"] == 1 and page["fetchedOnLoad"] == 0 and page["earlier"]["fetched"] == 1
    days = page["earlier"]["days"]
    assert len(days) == 1 and days[0]["when"] == "Nov 3, 2026, day 1"
    assert days[0]["headline"] and days[0]["bullets"] and days[0]["sources"]
    assert page["earlier"]["message"] is None and page["earlier"]["open"]


@jsdom
def test_a_first_day_story_has_no_earlier_days(site):
    page = open_page(site, f"{BASE}/#story-{edition(site)['stories'][0]['id']}")
    assert page["storyTitle"] and page["earlierButtons"] == 0


@jsdom
def test_headlines_only_keeps_the_earlier_days_link(two_days):
    page = open_page(two_days, f"{BASE}/?length=headlines#story-{continuing(two_days)}")
    assert page["earlierButtons"] and len(page["earlier"]["days"]) == 1


@jsdom
@pytest.mark.parametrize("research", ["missing", "down"])
def test_earlier_days_say_so_when_the_index_is_unavailable(two_days, research):
    page = open_page(two_days, f"{BASE}/#story-{continuing(two_days)}", research)
    assert page["errors"] == []
    assert page["earlier"]["days"] == [] and "aren't available" in page["earlier"]["message"]


@jsdom
def test_a_link_to_a_story_outside_todays_edition(two_days):
    data = json.loads((two_days / "research.json").read_text())
    old = next(s for s in data["stories"] if s["date"] == "2026-11-03")
    page = open_page(two_days, f"{BASE}/#story-{old['id']}")
    assert page["errors"] == [] and page["storyTitle"] == old["headline"]
    assert page["storyNote"] == "From the edition of Tuesday, November 3, 2026."


@jsdom
def test_a_link_to_a_story_we_no_longer_have(site):
    page = open_page(site, f"{BASE}/#story-999999")
    assert page["errors"] == [] and page["storyTitle"] == "This story isn't available"


@jsdom
def test_every_page_has_a_footer_and_a_link_preview(site):
    page = open_page(site, f"{BASE}/")
    assert page["footLinks"] == 6 and page["socialImage"] == f"{BASE}/brand/social.png"
    assert (site / "brand" / "social.png").exists() and (site / "brand" / "favicon.png").exists()
    for path in ("index.html", "editions/index.html", "offline/index.html"):
        html = (site / path).read_text()
        assert re.search(r'<a [^>]*class="logo[^>]*aria-label="The Standard Edition"', html), path
        for icon in ("favicon.png", "favicon.svg"):
            assert (site / "brand" / icon).is_file() and re.search(rf'<link rel="icon"[^>]*brand/{icon}\?v=3"', html), path


@jsdom
def test_page_says_when_it_could_not_read_a_feed(tmp_path, site):
    html = (site / "index.html").read_text()
    copy = tmp_path / "site"
    shutil.copytree(site, copy)
    source = next(iter(json.loads((site / "edition.json").read_text())["sources"]))
    (copy / "index.html").write_text(html.replace('"feeds_down": []', f'"feeds_down": ["{source}"]'))
    assert "couldn't read" in open_page(copy, f"{BASE}/")["notices"][0]


@jsdom
def test_about_page_shows_a_contact_address_only_when_there_is_one(tmp_path, site):
    assert open_page(site, f"{BASE}/")["contactEmail"] is None
    copy = tmp_path / "site"
    shutil.copytree(site, copy)
    html = (site / "index.html").read_text()
    (copy / "index.html").write_text(html.replace('"contact_email": ""', '"contact_email": "desk@example.org"'))
    assert "desk@example.org" in open_page(copy, f"{BASE}/")["contactEmail"]


def with_data(site, tmp_path, **changes):
    """A copy of the site whose page data has `changes` applied."""
    raw = (site / "edition.json").read_text()
    copy = tmp_path / "site"
    shutil.copytree(site, copy)
    html = (site / "index.html").read_text()
    assert raw.replace("</", "<\\/") in html
    new = json.dumps({**json.loads(raw), **changes}, ensure_ascii=False).replace("</", "<\\/")
    (copy / "index.html").write_text(html.replace(raw.replace("</", "<\\/"), new))
    return copy


@jsdom
def test_page_says_when_the_edition_is_old(tmp_path, site):
    page = open_page(with_data(site, tmp_path, edition="2026-10-01", sample=False), f"{BASE}/")
    assert page["errors"] == [] and page["notices"][0].startswith("This edition is out of date.")
    assert "A newer one hasn't been published yet." in page["notices"][0]


@jsdom
def test_page_with_no_stories_says_so(tmp_path, site):
    page = open_page(with_data(site, tmp_path, stories=[]), f"{BASE}/")
    assert page["errors"] == [] and page["lede"] == "No stories in this edition." and not page["ledeHidden"]


@jsdom
def test_every_top_story_has_a_summary_and_its_category_symbol(site):
    page = open_page(site, f"{BASE}/")
    assert page["errors"] == [] and page["summaries"] == 5 and len(page["symbols"]) >= 5
    # The name is there in words, and the drawing beside it is left out for screen readers.
    assert all(s["name"] in TOPICS.values() and s["drawn"] and s["hidden"] == "true" for s in page["symbols"])
    # Every category has a drawing, so a new one can't ship without it.
    assert page["symbolKey"] == [{"name": name, "drawn": True} for name in TOPICS.values()]


@jsdom
def test_story_page_shows_each_side_reposts_and_a_way_to_report_a_mistake(site):
    data = json.loads((site / "edition.json").read_text())
    storm = next(s for s in data["stories"] if "Port Avery" in s["headline"])
    page = open_page(site, f"{BASE}/#story-{storm['id']}")
    assert page["errors"] == [] and "What each side reported" in page["storyHeads"]
    assert page["sideSaid"] == [" ".join(storm["sides"][side]) for side in ("left", "center", "right")]
    assert any("same report as Capital Wire" in who for who in page["storySides"])
    lines = " ".join(page["storyLines"])
    assert "first outlet we read" in lines and "1 outlet repeated another's report, so this rests on 4 separate reports." in lines
    assert "template=wrong-story.yml" in page["wrongLink"] and "story=" in page["wrongLink"]
    assert not storm["related"] and page["relatedLinks"]
    assert f"More in {data['topics'][storm['topic']]}" in page["storyHeads"] and "Related stories" not in page["storyHeads"]


@jsdom
def test_story_page_links_the_stories_about_the_same_thing(tmp_path, site):
    data = json.loads((site / "edition.json").read_text())
    first, *_, other = data["stories"]
    first["related"] = [other["id"], 9999]  # a story the page doesn't have is skipped
    page = open_page(with_data(site, tmp_path, stories=data["stories"]), f"{BASE}/#story-{first['id']}")
    assert page["errors"] == [] and "Related stories" in page["storyHeads"] and page["relatedLinks"] == 1


@jsdom
def test_a_side_alone_is_not_summarized(tmp_path, site):
    data = json.loads((site / "edition.json").read_text())
    storm = next(s for s in data["stories"] if "Port Avery" in s["headline"])
    left = next(sid for sid, src in data["sources"].items() if src["lean"] == "right")
    keep = [a["source_id"] for a in storm["articles"] if data["sources"][a["source_id"]]["lean"] == "center"]
    off = ",".join(sid for sid in {a["source_id"] for a in storm["articles"]} if sid not in keep)
    page = open_page(site, f"{BASE}/?exclude={off}#story-{storm['id']}")
    assert page["errors"] == [] and page["sideSaid"] == [] and "Who covered it" in page["storyHeads"]


@jsdom
def test_a_market_value_that_lags_shows_its_own_date(tmp_path, site):
    markets = json.loads((site / "edition.json").read_text())["markets"]
    markets[-1]["date"] = "2026-10-30"
    page = open_page(with_data(site, tmp_path, markets=markets), f"{BASE}/")
    assert page["errors"] == [] and page["closeDates"] == [" as of Oct 30"]
    assert page["closesTitle"] == "Sample market closes, Nov 3"


@jsdom
def test_the_fred_notice_goes_away_with_the_closes(tmp_path, site):
    page = open_page(with_data(site, tmp_path, markets=[]), f"{BASE}/")
    assert page["errors"] == [] and page["closesHidden"] and page["fredNotice"] is None


@jsdom
def test_market_values_on_one_day_show_no_extra_dates(site):
    assert open_page(site, f"{BASE}/")["closeDates"] == []


@jsdom
def test_stock_indexes_are_a_link_without_numbers(site):
    # Their owners don't allow the values to be republished.
    page = open_page(site, f"{BASE}/")
    assert page["stockLink"] == "See the S&P 500, Nasdaq and Dow on FRED"
    assert not any(re.search("S&P|Nasdaq|Dow", close) for close in page["closes"])


def test_every_tab_opens_a_view():
    page = (config.ROOT / "web" / "index.html").read_text()
    views = re.findall(r'<a href="#[\w-]+" data-view="([\w-]+)"', page)
    assert "about" in views
    app = (config.ROOT / "web" / "app.js").read_text()
    for view in views:
        assert f'id="view-{view}"' in page and f'"{view}"' in app


def test_function_serves_custom_weights_and_a_named_feed(site, tmp_path):
    plain, weighted, same = serve(site, tmp_path, f"{BASE}/feed.xml", f"{BASE}/feed.xml?weights=0,0,0,100&recipe=Records",
                                  f"{BASE}/feed.xml?weights=40,25,10,25")
    assert same["body"] == plain["body"]
    root = ET.fromstring(weighted["body"]).find("channel")
    assert root.findtext("title") == "The Standard Edition (reader recipe: Records)"
    assert [i.findtext("title") for i in root.findall("item")] != \
        [i.findtext("title") for i in ET.fromstring(plain["body"]).findall("./channel/item")]


@jsdom
def test_front_page_shows_what_each_side_ran_and_what_one_side_missed(site):
    page = open_page(site, f"{BASE}/")
    assert page["errors"] == [] and page["oneSide"] and page["gapSides"]
    assert page["leadLink"].startswith("#story-")
    assert all(link.startswith("#story-") and link[1:] in page["anchors"] for link in page["oneSide"])


def test_page_is_a_real_document_that_fits_a_phone(site):
    html = (site / "index.html").read_text()
    assert html.lower().startswith("<!doctype html>")
    assert 'name="viewport"' in html.split("<style>")[0]


@jsdom
def test_a_cited_rating_links_to_its_page_and_credits_the_rater(tmp_path, site):
    sources = edition(site)["sources"]
    plain = open_page(site, f"{BASE}/")
    assert plain["errors"] == [] and plain["ratingCredit"] is False
    assert any("Starting label" in row["text"] for row in plain["sourceRows"])

    sid = next(i for i, s in sources.items() if s["type"] != "primary")
    sources[sid] = {**sources[sid], "ratings": {"AllSides": "Lean Left"},
                    "rating_sources": {"AllSides": {"url": "https://example.test/rating", "checked": "2026-11-15"}}}
    page = open_page(with_data(site, tmp_path, sources=sources), f"{BASE}/")
    row = next(r for r in page["sourceRows"] if r["links"])
    assert page["errors"] == [] and page["ratingCredit"] is True
    assert row["links"] == ["https://example.test/rating"]
    assert "AllSides: Lean Left (checked Nov 15, 2026)" in row["text"]


@jsdom
def test_only_hand_set_labels_are_called_starting_assumptions(tmp_path, site):
    """An unrated outlet has no label to doubt, and one label is worded as one."""
    sources = edition(site)["sources"]
    outlets = [i for i, s in sources.items() if s["type"] != "primary" and s["lean"] != "unrated"]
    rated = {**sources, **{i: {**sources[i], "ratings": {"AllSides": "Center"}} for i in outlets}}
    rated["quiet"] = {**sources[outlets[0]], "name": "Quiet Gazette", "lean": "unrated", "ratings": {}}

    page = open_page(with_data(site, tmp_path / "all", sources=rated), f"{BASE}/")
    assert page["errors"] == [] and "starting assumption" not in page["healthText"]
    row = next(r for r in page["sourceRows"] if "Quiet Gazette" in r["text"])
    assert "No rating" in row["text"] and "Starting label" not in row["text"]

    rated[outlets[0]] = sources[outlets[0]]
    page = open_page(with_data(site, tmp_path / "one", sources=rated), f"{BASE}/")
    assert "1 outlet label is a provisional starting assumption." in page["healthText"]


# ---- What each page shows first, and what it keeps closed ----

@jsdom
def test_today_ends_its_stories_before_the_small_print(site):
    order = open_page(site, f"{BASE}/")["todayOrder"]
    assert order[-4:] == ["front", "below", "see-all", "colophon"]


@jsdom
def test_today_says_once_that_summaries_are_generated(tmp_path, site):
    stories = edition(site)["stories"]
    for s in stories:
        s["written_by"] = "a-model"
    page = open_page(with_data(site, tmp_path, stories=stories), f"{BASE}/")
    # The lead says it, so the stories under it don't.
    assert page["errors"] == [] and "AI-generated summary. Check the original reporting." in page["lead"]
    assert page["alsoNote"] is None and page["rowProvenance"] == []
    # Where a row's words came another way, the row still says so.
    for s in stories[::2]:
        s["written_by"] = "fallback"
    mixed = with_data(site, tmp_path / "mixed", stories=stories)
    page = open_page(mixed, f"{BASE}/")
    assert ("AI-generated summary. Check the original reporting." in page["lead"]) == (page["alsoNote"] is None)
    assert 0 < len(page["rowProvenance"]) < 4 and set(page["rowProvenance"]) == {"Automated fallback summary from source material."}
    page = open_page(mixed, f"{BASE}/?threshold=broad#all-stories")
    assert page["allKey"] == "Summaries are AI-generated."
    fallback = {s["headline"] for s in stories if s["written_by"] == "fallback"}
    assert {row["headline"] for row in page["index"] if row["provenance"]} == fallback
    # Everything in a sample edition is invented, which the bar at the top says.
    page = open_page(site, f"{BASE}/")
    assert page["alsoNote"] is None and page["allKey"] is None and page["rowProvenance"] == []


@jsdom
def test_when_the_lead_was_written_another_way_the_rest_say_theirs_are_generated(tmp_path, site):
    lead = open_page(site, f"{BASE}/")["lead"][0]
    stories = edition(site)["stories"]
    for s in stories:
        s["written_by"] = "fallback" if s["headline"] == lead else "a-model"
    page = open_page(with_data(site, tmp_path, stories=stories), f"{BASE}/")
    assert page["errors"] == [] and page["alsoNote"] == "Summaries are AI-generated."


@jsdom
def test_today_leaves_a_plain_gap_to_the_scale_and_explains_a_doubtful_one(tmp_path, site):
    page = open_page(site, f"{BASE}/")
    assert page["errors"] == [] and page["oneSide"] and page["oneSideWords"] == []
    for words in ("Each mark", "No coverage found in the", "on this story alone", "Among the outlets we read"):
        assert words not in page["todayText"]
    data = edition(site)
    down = [sid for sid, src in data["sources"].items() if src["lean"] == "center"]
    page = open_page(with_data(site, tmp_path, feeds_down=down), f"{BASE}/")
    assert page["oneSideWords"] and all("couldn't read" in words for words in page["oneSideWords"])
    # A side can look empty because of what the reader turned off, so then it says so.
    page = open_page(site, f"{BASE}/?exclude={down[0]}")
    assert page["alsoNote"].endswith("in the outlets you kept.")
    assert page["oneSideWords"] and all(words.startswith("Among the outlets you kept, only") for words in page["oneSideWords"])


@jsdom
def test_all_stories_is_an_index(site):
    page = open_page(site, f"{BASE}/?threshold=broad#all-stories")
    stories = {s["headline"]: s for s in edition(site)["stories"]}
    assert page["errors"] == [] and {row["headline"] for row in page["index"]} == set(stories)
    for row in page["index"]:
        assert row["first"] == stories[row["headline"]]["bullets"][0] and row["more"] == 0
        assert row["scale"] or row["note"]
    only_headlines = open_page(site, f"{BASE}/?threshold=broad&length=headlines#all-stories")["index"]
    assert len(only_headlines) == len(stories) and not any(row["first"] for row in only_headlines)


@jsdom
def test_all_stories_never_blames_our_feeds_for_an_outlet_the_reader_turned_off(site):
    data = edition(site)
    left = [sid for sid, src in data["sources"].items() if src["lean"] == "left"]
    page = open_page(site, f"{BASE}/?threshold=broad&exclude={','.join(left)}#all-stories")
    striped = [row for row in page["index"] if "Left: 0" in row["counts"]]
    assert striped and "no coverage found on that side in the outlets you kept" in page["allKey"]
    assert all("No coverage found in the feeds you kept from " in row["scale"] for row in striped)
    page = open_page(site, f"{BASE}/?threshold=broad#all-stories")
    assert page["allKey"] is None and not any("you kept" in (row["scale"] or "") for row in page["index"])


@jsdom
def test_all_stories_says_why_a_side_is_unknown_or_separate(tmp_path, site):
    data = edition(site)
    down = [sid for sid, src in data["sources"].items() if src["lean"] == "right"]
    page = open_page(with_data(site, tmp_path, feeds_down=down), f"{BASE}/?threshold=broad#all-stories")
    unknown = [row for row in page["index"] if "Right: unknown" in row["counts"]]
    assert unknown and all("couldn't read" in row["note"] for row in unknown)
    assert not any(row["note"] for row in page["index"] if row["scale"] and row not in unknown)
    # When it's the whole edition, the page says it once.
    page = open_page(with_data(site, tmp_path / "old", coverage_known=False), f"{BASE}/?threshold=broad#all-stories")
    assert "don't have a full record of which feeds" in page["allKey"]
    assert any("Right: unknown" in row["counts"] for row in page["index"]) and not any(row["note"] for row in page["index"] if row["scale"])


@jsdom
def test_outlets_says_what_it_compares_only_when_it_can(tmp_path, site):
    wide = {"stories": [edition(site)["stories"][0]["id"]], "ran": {}, "elsewhere": [], "subject": None}
    def key(name, **changes):
        return open_page(with_data(site, tmp_path / name, **changes), f"{BASE}/#outlets")["outletsKey"]
    assert key("none", wide=[]).startswith("No story today was covered by every side")
    assert key("one", wide=[wide]).startswith("Every side covered 1 story today.")
    assert key("subject", wide=[{**wide, "subject": "Kessland"}]).startswith("Every side covered 1 big subject today.")
    assert key("both", wide=[wide, {**wide, "subject": "Kessland"}]).startswith("Every side covered 2 stories and big subjects today.")
    # With no record of what we read, we can't say that nothing was covered by every side.
    assert key("unread", wide=[], coverage_known=False) is None and key("unread2", wide=[wide], coverage_known=False) is None


@jsdom
def test_the_lead_opens_with_its_headline_and_names_its_record_under_the_scale(site):
    page = open_page(site, f"{BASE}/")
    headline, scale, record = page["lead"][:3]
    assert headline.startswith("Westmark adds 14,200 jobs") and "Left: 1" in scale
    assert record == "Backed by a government record." and page["leadBadges"] == []


@jsdom
def test_the_lead_leaves_continuing_story_to_its_own_page(tmp_path, two_days):
    stories = edition(two_days)["stories"]
    for s in stories:
        s["day"] = 2
    copy = with_data(two_days, tmp_path, stories=stories)
    assert "Continuing story" not in open_page(copy, f"{BASE}/")["leadBadges"]


@jsdom
def test_a_past_story_opened_here_says_how_it_was_written(two_days):
    data = json.loads((two_days / "research.json").read_text())
    old = next(s for s in data["stories"] if s["date"] == "2026-11-03")
    assert open_page(two_days, f"{BASE}/#story-{old['id']}")["storyProvenance"] == ["Sample summary. Invented demonstration data."]


def test_rows_share_heights_only_where_their_columns_work():
    """The rows' columns use :has. A browser with subgrid alone would print a row's parts over each other."""
    css = (config.ROOT / "web" / "style.css").read_text()
    guards = re.findall(r"@supports ([^{]*subgrid[^{]*)\{", css)
    assert len(guards) >= 2 and all("selector(:has(a))" in guard for guard in guards)


@jsdom
def test_outlets_keeps_its_lists_closed_and_counts_them(site):
    page = open_page(site, f"{BASE}/#outlets")
    assert page["errors"] == [] and not any(row["open"] for row in page["outlets"])
    counted = [row for row in page["outlets"] if row["ratio"]]
    assert counted
    for row in counted:
        # The short count on the page is whole in the bar's own label.
        assert row["ratio"].lower().startswith(f"covered {row['count'].lower()} ") and "that every side covered" in row["ratio"]
        assert row["closed"] != "Details" if row["items"] else True


@jsdom
def test_how_it_works_shows_ten_scores_and_keeps_the_rest(site):
    scores = open_page(site, f"{BASE}/#how-it-works")["scores"]
    total = len(edition(site)["stories"])
    assert scores == {"shown": 10, "closed": total - 10, "label": f"See {total - 10} more scores"}


@jsdom
def test_an_old_link_to_a_page_that_is_gone_opens_today(site):
    page = open_page(site, f"{BASE}/#ledger")
    assert page["errors"] == [] and page["title"] == open_page(site, f"{BASE}/")["title"] and page["tabCount"] == 8


def test_permanent_pages_carry_the_same_menu(site):
    def menu(path):
        nav = re.search(r'<nav class="tabs"[^>]*>(.*?)</nav>', (site / path).read_text(), re.S).group(1)
        return [(href.lstrip("/") or "#today", name) for href, name in re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', nav)]
    story = next((site / "editions" / DATE / "stories").glob("*/index.html")).relative_to(site)
    for path in ("editions/index.html", f"editions/{DATE}/index.html", story, "offline/index.html"):
        assert menu(path) == menu("index.html"), path
    current = [re.findall(r'aria-current="(\w+)">([^<]+)<', (site / path).read_text().split("</nav>")[0])
               for path in ("editions/index.html", f"editions/{DATE}/index.html", "offline/index.html")]
    assert current == [[("page", "Past editions")], [("true", "Past editions")], []]
