"""Opening any published day from the site, and saying when an edition last changed."""

import gzip
import json
import os
import re
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from standardedition import config, db, edition as edition_module, pipeline
from standardedition.archive import main as archive_main
from standardedition.edition import Edition
from standardedition.export_static import main as export_main
from standardedition.inputs import FixtureInputs
from standardedition.render import render_archive_index, render_archived_edition, render_page, updated_line
from standardedition.rewrite import MockWriter
from standardedition.sources import load_sources

SOURCES = load_sources(config.FIXTURE_SOURCES_PATH)
DATE = "2026-11-04"
MORNING, EVENING = "2026-11-04T11:20:00+00:00", "2026-11-04T21:20:00+00:00"


def clock(monkeypatch, time):
    for module in (pipeline, db):
        monkeypatch.setattr(module, "now_iso", lambda: time)


def build(tmp, day=DATE, inputs=None, writer=True):
    mock = MockWriter(config.FIXTURE_REWRITES_PATH, config.FIXTURE_ARTICLES_PATH) if writer else None
    pipeline.run(inputs or FixtureInputs(SOURCES), mock, tmp / "t.db", day, tmp / "archive")
    return json.loads((tmp / "archive" / f"{day}.json").read_text())


def export(tmp, name="site", database="t.db"):
    export_main(["--db", str(tmp / database), "--archive", str(tmp / "archive"), "--out", str(tmp / name), "--sample"])
    return tmp / name


def files(site):
    return {p.relative_to(site).as_posix(): p.read_bytes() for p in site.rglob("*") if p.is_file()}


class Without(FixtureInputs):
    """The sample data before one report arrived."""

    def __init__(self, sources, missing):
        super().__init__(sources)
        self.missing = missing

    def articles(self, since=None):
        arts, health = super().articles(since)
        return [a for a in arts if a.url != self.missing], health


# ---- When the stories last changed ----

def test_a_run_records_when_it_built_the_edition(tmp_path, monkeypatch):
    clock(monkeypatch, MORNING)
    assert build(tmp_path)["updated_at"] == MORNING


def test_a_second_run_that_changes_no_story_keeps_the_earlier_time(tmp_path, monkeypatch):
    clock(monkeypatch, MORNING)
    build(tmp_path)
    clock(monkeypatch, EVENING)
    second = build(tmp_path)
    assert second["updated_at"] == MORNING and second["generated_at"] == EVENING


def test_the_time_survives_a_lost_database_before_the_second_run(tmp_path, monkeypatch):
    """Each scheduled run starts from the edition files, not from the last run's database."""
    clock(monkeypatch, MORNING)
    build(tmp_path)
    (tmp_path / "t.db").unlink()
    archive_main(["restore", "--from", str(tmp_path / "archive"), "--db", str(tmp_path / "t.db")])
    clock(monkeypatch, EVENING)
    assert build(tmp_path)["updated_at"] == MORNING


def test_a_second_run_that_changes_a_story_moves_the_time(tmp_path, monkeypatch):
    whole = pipeline.run(FixtureInputs(SOURCES), None, tmp_path / "whole.db", DATE)
    late = max(whole.stories, key=lambda s: len(s.articles)).articles[-1].url
    clock(monkeypatch, MORNING)
    build(tmp_path, inputs=Without(SOURCES, late))
    clock(monkeypatch, EVENING)
    assert build(tmp_path)["updated_at"] == EVENING


def test_a_rewrite_that_changes_the_text_moves_the_time(tmp_path, monkeypatch):
    clock(monkeypatch, MORNING)
    build(tmp_path, writer=False)
    clock(monkeypatch, EVENING)
    assert build(tmp_path)["updated_at"] == EVENING


def test_an_unchanged_edition_with_no_recorded_time_stays_without_one(tmp_path):
    record = build(tmp_path)
    del record["updated_at"]
    (tmp_path / "archive" / f"{DATE}.json").write_text(json.dumps(record))
    (tmp_path / "t.db").unlink()
    archive_main(["restore", "--from", str(tmp_path / "archive"), "--db", str(tmp_path / "t.db")])
    assert build(tmp_path)["updated_at"] is None


def test_the_time_is_never_computed_at_export(tmp_path, monkeypatch):
    clock(monkeypatch, MORNING)
    build(tmp_path, "2026-11-03")
    build(tmp_path)
    first = files(export(tmp_path))
    clock(monkeypatch, "2031-01-01T00:00:00+00:00")
    archive_main(["restore", "--from", str(tmp_path / "archive"), "--db", str(tmp_path / "new.db")])
    assert files(export(tmp_path, "again", "new.db")) == first
    assert json.loads(first["edition.json"])["updated_at"] == MORNING
    assert MORNING.encode() in first[f"editions/{DATE}/index.html"]


def test_an_edition_file_from_before_the_field_loads_and_shows_no_time(tmp_path):
    record = build(tmp_path)
    del record["updated_at"]
    (tmp_path / "archive" / f"{DATE}.json").write_text(json.dumps(record))
    archive_main(["restore", "--from", str(tmp_path / "archive"), "--db", str(tmp_path / "old.db")])
    assert Edition.load(db.connect(tmp_path / "old.db"), SOURCES).updated_at is None
    site = export(tmp_path, database="old.db")
    assert "Last updated" not in (site / "editions" / DATE / "index.html").read_text()
    assert look(site)["updated"] is None


def test_the_first_archived_edition_shows_no_time():
    record = json.loads((config.ROOT / "archive" / "2026-11-13.json").read_text())
    assert "updated_at" not in record
    assert "Last updated" not in render_archived_edition(record, "https://news.example")


@pytest.mark.parametrize("stored, shown", [
    (EVENING, "November 4, 2026, 4:20 PM Eastern time"),
    ("2026-07-04T04:05:00+00:00", "July 4, 2026, 12:05 AM Eastern time"),  # daylight saving time
    ("2026-07-04T16:05:00+00:00", "July 4, 2026, 12:05 PM Eastern time"),
])
def test_a_page_without_scripts_names_the_time_zone(stored, shown):
    assert f'<time datetime="{stored}">{shown}</time>' in updated_line(stored)


# ---- The main page ----

LOOK = r"""
const {JSDOM}=require('jsdom'), fs=require('fs');
const dom=new JSDOM(fs.readFileSync(process.argv[1],'utf8'), {url:'https://news.example/',runScripts:'dangerously',pretendToBeVisual:true,
 beforeParse(w){w.scrollTo=()=>{};w.HTMLElement.prototype.scrollIntoView=()=>{};}});
const w=dom.window, d=w.document, $=id=>d.getElementById(id), button=$('choose-day'), panel=$('days'), month=$('days-month'), earlier=$('days-earlier'), later=$('days-later');
const links=()=>[...d.querySelectorAll('#day-grid a')].map(a=>a.getAttribute('href'));
const out={updated:$('updated').hidden?null:$('updated').textContent, offered:!button.hidden, closed:panel.hidden,
 note:$('days-note').textContent, months:[...month.options].map(o=>o.textContent)};
button.focus(); button.click();
out.opened=!panel.hidden&&button.getAttribute('aria-expanded')==='true';
out.first=links(); out.current=[...d.querySelectorAll('#day-grid [aria-current]')].map(a=>a.getAttribute('aria-label'));
out.weeks=[...d.querySelectorAll('#day-grid tbody tr')].map(r=>[...r.children].map(c=>c.textContent));
out.noLater=later.getAttribute('aria-disabled'); later.click(); out.stayed=month.value===month.options[0].value;
out.all=links(); while(earlier.getAttribute('aria-disabled')==='false'){earlier.click(); out.all.unshift(...links());}
out.said=$('announce').textContent;
month.value=month.options[0].value; month.dispatchEvent(new w.Event('change')); out.picked=links();
d.body.click(); out.clickedAway=panel.hidden; button.focus(); button.click();
const escape=()=>d.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
escape(); out.escapedAtOnce=panel.hidden&&d.activeElement===button; button.click();
const stops=[...d.querySelectorAll('a,button,select')]; out.next=stops[stops.indexOf(button)+1]===earlier;
earlier.focus(); out.stayedOpen=!panel.hidden; $('theme-toggle').focus(); out.tabbedOut=panel.hidden; button.click();
d.querySelector('#day-grid a').focus();
escape();
out.escaped=panel.hidden&&d.activeElement===button&&button.getAttribute('aria-expanded')==='false';
console.log(JSON.stringify(out)); w.close();
"""


def look(site: Path, zone="America/New_York") -> dict:
    result = subprocess.run(["node", "-e", LOOK, str(site / "index.html")], cwd=config.ROOT, capture_output=True,
                            text=True, check=True, env={**os.environ, "TZ": zone})
    return json.loads(result.stdout)


def page(tmp_path, days, updated_at=EVENING, edition=DATE):
    """The main page with a chosen history, without building every day of it."""
    data = Edition(edition, [], SOURCES, updated_at=updated_at).page_data("https://news.example", days=days)
    (tmp_path / "index.html").write_text(render_page(data))
    return tmp_path


@pytest.mark.parametrize("zone, shown", [
    ("America/New_York", "Last updated 4:20 PM EST"),
    ("America/Chicago", "Last updated 3:20 PM CST"),
    ("America/Los_Angeles", "Last updated 1:20 PM PST"),
    ("Pacific/Honolulu", "Last updated 11:20 AM HST"),
    ("Asia/Tokyo", "Last updated Nov 5, 6:20 AM GMT+9"),  # another date there, so it's named
])
def test_the_main_page_shows_the_readers_own_time(tmp_path, zone, shown):
    assert re.sub(r"\s", " ", look(page(tmp_path, [DATE]), zone)["updated"]) == shown


def test_the_calendar_works_from_the_keyboard(tmp_path):
    seen = look(page(tmp_path, [DATE]))
    assert seen["escapedAtOnce"] and seen["escaped"]  # from the button, and from a day
    assert seen["next"] and seen["stayedOpen"] and seen["tabbedOut"]  # it never covers what has focus


def test_one_edition_is_marked_on_its_month(tmp_path):
    seen = look(page(tmp_path, [DATE]))
    assert seen["offered"] and seen["closed"] and seen["opened"] and seen["clickedAway"]
    assert seen["first"] == seen["all"] == [f"/editions/{DATE}/"]
    assert seen["weeks"][0] == list("1234567") and seen["weeks"][-1] == ["29", "30"]
    assert seen["note"] == "Shaded days have an edition. The first was November 4, 2026."


@pytest.mark.parametrize("day, week, length", [
    ("2026-10-30", ["", "", "", "", "1", "2", "3"], 31), ("2028-02-29", ["", "", "1", "2", "3", "4", "5"], 29),
    ("2026-02-01", list("1234567"), 28), ("2026-08-31", ["", "", "", "", "", "", "1"], 31),
])
def test_both_calendars_put_each_day_under_its_weekday(tmp_path, day, week, length):
    weeks = look(page(tmp_path, [day], edition=day))["weeks"]
    assert weeks[0] == week and weeks[-1][-1] == str(length)
    body = re.search(r"<tbody>(.*?)</tbody>", render_archive_index([day], "https://news.example")).group(1)
    rows = [[re.sub("<.*?>", "", c) for c in re.findall(r"<td>(.*?)</td>", row)] for row in body.split("</tr>")[:-1]]
    assert rows[0] == week and [c for r in rows for c in r if c] == [c for r in weeks for c in r if c]


def test_hundreds_of_editions_stay_a_month_at_a_time_and_skip_missing_days(tmp_path):
    days = [str(date(2026, 11, 4) - timedelta(days=n)) for n in range(800) if n % 9 != 4]
    seen = look(page(tmp_path, days))
    assert seen["all"] == [f"/editions/{d}/" for d in reversed(days)]
    assert seen["first"] == seen["picked"] == [f"/editions/{d}/" for d in reversed(days) if d > "2026-11"]
    assert seen["months"][0] == "November 2026" and seen["noLater"] == "true" and seen["stayed"]
    assert seen["current"] == ["Wednesday, November 4, 2026"] and seen["escaped"] and "editions." in seen["said"]


def test_years_of_editions_barely_add_to_the_page(tmp_path):
    def size(days):
        return len(gzip.compress((page(tmp_path, days) / "index.html").read_bytes(), mtime=0))
    decade = [str(date(2026, 11, 4) - timedelta(days=n)) for n in range(3650)]
    assert size(decade) - size([DATE]) < 2_000


def test_every_day_offered_has_a_page_and_every_page_is_offered(tmp_path):
    for day in ("2026-10-30", "2026-11-03", DATE):
        build(tmp_path, day)
    site = export(tmp_path)
    pages = {p.parent.name for p in (site / "editions").glob("*/index.html")}
    assert pages == {"2026-10-30", "2026-11-03", DATE}
    assert {href.split("/")[2] for href in look(site)["all"]} == pages


def test_the_live_edition_is_offered_before_it_is_archived(tmp_path):
    build(tmp_path)
    export_main(["--db", str(tmp_path / "t.db"), "--archive", str(tmp_path / "none"), "--out", str(tmp_path / "site"), "--sample"])
    assert look(tmp_path / "site")["all"] == [f"/editions/{DATE}/"]
    assert "Last updated" in (tmp_path / "site" / "editions" / DATE / "index.html").read_text()


def test_without_scripts_the_page_links_to_every_edition(tmp_path):
    fallback = re.search(r"<noscript>.*?</noscript>", (page(tmp_path, [DATE]) / "index.html").read_text(), re.S).group()
    assert 'href="/editions/"' in fallback and "4:20 PM Eastern time" in fallback


# ---- Dated pages ----

def neighbors(day, days):
    html = render_archived_edition({"edition": day, "stories": []}, "https://news.example", days)
    return dict(re.findall(r'<a rel="(prev|next)" href="/editions/([\d-]+)/">', html))


def test_dated_pages_link_to_the_nearest_published_days():
    days = ["2026-10-30", "2026-11-03", "2026-11-04"]
    assert neighbors("2026-11-03", days) == {"prev": "2026-10-30", "next": "2026-11-04"}
    assert neighbors("2026-10-30", days) == {"next": "2026-11-03"}
    assert neighbors("2026-11-04", days) == {"prev": "2026-11-03"}
    assert neighbors("2026-11-04", ["2026-11-04"]) == {}


def test_the_index_is_calendars_with_the_newest_year_first():
    html = render_archive_index(["2027-01-02", "2026-12-30", "2026-11-04", "2026-11-03"], "https://news.example")
    assert re.findall(r"<h2>(.*?)</h2>", html) == ["2027", "2026"]
    assert re.findall(r"<caption>(.*?)</caption>", html) == ["January", "November", "December"]
    assert re.findall(r'href="/editions/([\d-]+)/"', html) == ["2027-01-02", "2026-11-03", "2026-11-04", "2026-12-30"]
    assert "The first was Tuesday, November 3, 2026." in html


YEARS = r"""
const {JSDOM}=require('jsdom'), fs=require('fs');
const dom=new JSDOM(fs.readFileSync(process.argv[1],'utf8'), {url:'https://news.example/editions/'+process.argv[2],runScripts:'dangerously'});
const w=dom.window, d=w.document, pick=d.getElementById('year');
const shown=()=>[...d.querySelectorAll('.year')].filter(y=>!y.hidden).map(y=>y.id).join();
const out={menu:pick&&!pick.parentNode.hidden, options:pick&&[...pick.options].map(o=>o.value), first:shown()};
if(pick){pick.value='2025'; pick.dispatchEvent(new w.Event('change')); out.then=shown(); out.address=w.location.search;
 w.history.back(); setTimeout(()=>{out.back=shown()+' '+pick.value; console.log(JSON.stringify(out)); w.close();},50);}
else console.log(JSON.stringify(out));
"""


def browse(tmp_path, days, address=""):
    (tmp_path / "index.html").write_text(render_archive_index(days, "https://news.example"))
    result = subprocess.run(["node", "-e", YEARS, str(tmp_path / "index.html"), address],
                            cwd=config.ROOT, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def test_the_index_shows_one_year_at_a_time(tmp_path):
    days = ["2025-12-30", "2026-11-04", "2027-01-02"]
    assert browse(tmp_path, days) == {"menu": True, "options": ["2027", "2026", "2025"], "first": "2027", "then": "2025",
                            "address": "?year=2025", "back": "2027 2027"}
    assert browse(tmp_path, days, "?year=2026")["first"] == "2026"
    assert browse(tmp_path, days, "?year=1999")["first"] == "2027"
    assert browse(tmp_path, ["2026-11-04"]) == {"menu": None, "options": None, "first": "2026"}


def test_without_scripts_the_index_lists_every_year():
    html = render_archive_index(["2025-12-30", "2026-11-04"], "https://news.example")
    assert '<p class="pick-year" hidden>' in html and not re.search(r'class="year"[^>]* hidden', html)


def test_the_index_with_no_editions_still_opens():
    assert "<h1>Past editions</h1>" in render_archive_index([], "https://news.example")


def test_days_are_grouped_by_month():
    assert edition_module._by_month(["2026-10-30", "2026-11-03", "2026-11-04"]) == {"2026-11": [4, 3], "2026-10": [30]}
