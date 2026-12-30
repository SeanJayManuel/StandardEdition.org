"""Published citations survive beyond the research window without JavaScript."""
import json
import subprocess
from html.parser import HTMLParser

import pytest

from standardedition import config, render


SNAPSHOT = {
    "edition": "2025-01-02", "sources": {"old": {"name": "Historical outlet", "lean": "left", "type": "national"}},
    "articles": [{"source_id": "old", "url": "https://example.org/report", "title": "Original report"}],
    "stories": [{"id": 7, "headline": "An old <story>", "bullets": ["A durable fact."], "articles": ["https://example.org/report"], "written_by": "test-model", "checks": {"method": "numbers"}}],
    "feeds_down": [],
}


def test_story_is_readable_and_has_its_own_metadata_without_javascript():
    page = render.render_archived_story(SNAPSHOT, SNAPSHOT["stories"][0], "https://news.example")
    assert "A durable fact." in page and "Historical outlet" in page
    assert '<script' not in page
    assert '<title>An old &lt;story&gt; | The Standard Edition</title>' in page
    assert 'rel="canonical" href="https://news.example/editions/2025-01-02/stories/7/"' in page
    assert 'property="og:title" content="An old &lt;story&gt;"' in page
    assert "AI-generated" in page and "test-model" in page
    assert "Number presence" in page


def provenance_in_the_reader(story, sources):
    """The line web/evidence.js writes beside a summary."""
    script = """require(process.argv[1]);
        const [story, sources] = JSON.parse(process.argv[2]);
        const el = (tag, props) => props.text;
        console.log(globalThis.EditionEvidence.create({ sources }, el).provenance(story));"""
    done = subprocess.run(["node", "-e", script, str(config.ROOT / "web" / "evidence.js"), json.dumps([story, sources])],
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.mark.parametrize("writer, reader_line", [
    ("test-model", "AI-generated summary. Headline from A & B News. Check the original reporting."),
    ("fallback", "Automated fallback summary from source material. Headline from A & B News."),
])
def test_an_outlets_title_is_credited_to_the_outlet(writer, reader_line):
    snapshot = json.loads(json.dumps(SNAPSHOT))
    snapshot["sources"]["old"]["name"] = "A & B News"
    story = snapshot["stories"][0]
    story["written_by"] = writer
    story["checks"]["headline"] = {"from": "outlet", "status": "unchecked", "sources": [{"source_id": "old", "url": "", "quote": ""}]}
    assert "Headline from A &amp; B News." in render.render_archived_story(snapshot, story, "https://news.example")
    assert provenance_in_the_reader(story, snapshot["sources"]) == reader_line
    story["checks"]["headline"]["from"] = "rewrite"
    assert "Headline from" not in render.render_archived_story(snapshot, story, "https://news.example")
    assert "Headline from" not in provenance_in_the_reader(story, snapshot["sources"])


def test_archive_keeps_historical_sources_and_safe_links():
    snapshot = json.loads(json.dumps(SNAPSHOT))
    snapshot["articles"][0]["url"] = "javascript:bad()"
    snapshot["stories"][0]["articles"] = ["javascript:bad()"]
    page = render.render_archived_story(snapshot, snapshot["stories"][0], "https://news.example")
    assert 'href="javascript:' not in page
    assert "Historical outlet" in page


def test_archive_index_and_edition_link_to_durable_pages():
    page = render.render_archived_edition(SNAPSHOT, "https://news.example")
    assert '/editions/2025-01-02/stories/7/' in page
    assert "A durable fact." in page
    index = render.render_archive_index(["2025-01-02"], "https://news.example")
    assert '/editions/2025-01-02/' in index


def test_a_past_day_says_how_its_summaries_were_written():
    snapshot = json.loads(json.dumps(SNAPSHOT))
    first = snapshot["stories"][0]
    borrowed = {"method": "numbers", "headline": {"from": "outlet", "sources": [{"source_id": "old", "url": "", "quote": ""}]}}
    snapshot["stories"] += [{**first, "id": 8, "written_by": "fallback"}, {**first, "id": 9, "checks": borrowed}, {**first, "id": 10, "written_by": ""}]
    page = render.render_archived_edition(snapshot, "https://news.example")
    assert page.count("Summaries are AI-generated.") == 1
    notes = [part.split("</p>")[0] for part in page.split('<p class="hint">')[1:]]
    assert notes == ["Automated fallback summary.", "AI-generated summary. Headline from Historical outlet.", "Summary provenance not recorded."]
    snapshot["stories"] = snapshot["stories"][1:2]
    assert "AI-generated" not in render.render_archived_edition(snapshot, "https://news.example").split("<main")[1]


def test_versioned_article_references_and_claim_evidence_are_preserved():
    snapshot = json.loads(json.dumps(SNAPSHOT))
    snapshot["articles"][0]["key"] = "https://example.org/report#edition-event-signed"
    snapshot["stories"][0]["articles"] = [snapshot["articles"][0]["key"]]
    snapshot["stories"][0]["checks"]["claims"] = [{"text": "A durable fact.", "status": "model-supported", "sources": [{"source_id": "old", "url": "https://example.org/report", "quote": "The original quoted evidence."}]}]
    page = render.render_archived_story(snapshot, snapshot["stories"][0], "https://news.example")
    assert "Original report" in page
    assert "The original quoted evidence." in page
    assert 'href="https://example.org/report"' in page
    assert '#edition-event-' not in page


def test_export_retains_pages_older_than_research_and_copies_fonts(tmp_path):
    from standardedition.pipeline import main as run
    from standardedition.export_static import main as export
    archive, db, site = tmp_path / "archive", tmp_path / "data.db", tmp_path / "site"
    run(["run", "--fixtures", "--mock-llm", "--date", "2026-11-04", "--db", str(db), "--archive", str(archive)])
    (archive / "2025-01-02.json").write_text(json.dumps({**SNAPSHOT, "format": 2}))
    export(["--db", str(db), "--archive", str(archive), "--out", str(site), "--sample", "--base-url", "https://news.example"])
    old = site / "editions/2025-01-02/stories/7/index.html"
    assert old.exists() and "A durable fact." in old.read_text()
    assert "2025-01-02" in (site / "editions/index.html").read_text()
    assert "2025-01-02" not in (site / "research.json").read_text()
    assert "/editions/2025-01-02/stories/7/" in (site / "sitemap.xml").read_text()
    assert (site / "brand/fonts/Literata.woff").exists() or list((site / "brand/fonts").glob("*.woff"))
    html = (site / "index.html").read_text()
    assert "Reader settings need JavaScript" in html


def test_local_preview_serves_archived_story_without_restoring_database(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from standardedition import config, web
    archive = tmp_path / "archive"
    archive.mkdir()
    (archive / "2025-01-02.json").write_text(json.dumps(SNAPSHOT))
    monkeypatch.setattr(config, "ARCHIVE_DIR", archive)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "empty.db")
    client = TestClient(web.app)
    page = client.get("/editions/2025-01-02/stories/7/")
    assert page.status_code == 200 and "A durable fact." in page.text
    assert client.get("/editions/2025-01-02/stories/999/").status_code == 404
    assert client.get("/editions/../../").status_code == 404
    assert client.get("/story-index.json").json()["7"] == "/editions/2025-01-02/stories/7/"
    assert "2025-01-02" in client.get("/editions/").text
    assert client.get("/archive/2025-01-02.json").json()["edition"] == "2025-01-02"
    assert client.get("/archive/2025-01-03.json").status_code == 404
