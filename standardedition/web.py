"""The reader site.

    uvicorn standardedition.web:app --reload

Routes
    /                       today's edition (or ?date=YYYY-MM-DD); settings read from the query string
    /feed.xml               RSS, filtered by the same query parameters (needs node)
    /feeds/blind-spots.xml  RSS of the stories only one side ran (needs node)
    /api/edition.json       the edition as JSON (same data the page embeds)
    /api/docs.md            the public API docs
    /healthz                liveness check
"""

from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from . import config, research
from .db import connect
from .edition import Edition, NoEdition
from .reader import feeds
from .render import load_corrections, render_page
from .sources import load_sources

SAMPLE = os.environ.get("SE_SAMPLE") == "1"
app = FastAPI(title="Standard Edition", docs_url=None, redoc_url=None)
app.mount("/brand", StaticFiles(directory=config.ROOT / "web" / "brand"), name="brand")


def _edition(date: str | None) -> Edition:
    conn = connect(config.DB_PATH)
    try:
        return Edition.load(conn, load_sources(config.sources_path(SAMPLE)), date)
    except NoEdition as exc:
        raise HTTPException(404, str(exc))
    finally:
        conn.close()


def _days() -> list[str]:
    """Every date with a page of its own, oldest first."""
    from .db import editions
    conn = connect(config.DB_PATH)
    try:
        return sorted({*editions(conn), *(p.stem for p in config.ARCHIVE_DIR.glob("????-??-??.json"))})
    finally:
        conn.close()


def _page_data(date: str | None, research_url: str | None = None) -> dict:
    return _edition(date).page_data(config.BASE_URL, sample=SAMPLE, corrections=load_corrections(),
                                    research_url=research_url, days=_days())


@app.get("/", response_class=HTMLResponse)
def index(date: str | None = Query(None)):
    try:
        return render_page(_page_data(date, research_url="research.json"))
    except HTTPException:
        latest = '<a href="/">See the latest edition</a>.' if date else "Check back after the next run."
        return HTMLResponse(f"<!doctype html><title>The Standard Edition</title>"
                            f"<p>There's no edition {'for that date' if date else 'yet'}. {latest}</p>", status_code=404)


@app.get("/api/edition.json")
def edition_json(date: str | None = Query(None)):
    return JSONResponse(_page_data(date))


@app.get("/feed.xml")
def feed(request: Request, date: str | None = None):
    xml = feeds(_page_data(date), [request.url.query])[0]
    return Response(xml, media_type="application/rss+xml; charset=utf-8",
                    headers={"Cache-Control": "public, max-age=900"})


@app.get("/feeds/blind-spots.xml")
def blindspot_feed():
    return Response(feeds(_page_data(None), [], blindspots=True)[0], media_type="application/rss+xml; charset=utf-8")


@app.get("/research.json")
def research_json():
    conn = connect(config.DB_PATH)
    try:
        return JSONResponse(research.build(conn, load_sources(config.sources_path(SAMPLE))))
    finally:
        conn.close()


@app.get("/api/docs.md", response_class=PlainTextResponse)
def api_docs():
    return (config.ROOT / "docs" / "api.md").read_text()


@app.get("/healthz")
def healthz():
    return {"ok": True}


# Durable reading routes use archived snapshots, never the rolling research index.
def _snapshot(date: str) -> dict:
    import json
    import re
    from .render import load_corrections
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise HTTPException(404, "Unknown edition")
    path = config.ARCHIVE_DIR / f"{date}.json"
    if path.is_file():
        return {**json.loads(path.read_text()), "sample": SAMPLE}
    edition = _edition(date)
    data = edition.page_data(config.BASE_URL, sample=SAMPLE, corrections=load_corrections())
    for story, original in zip(data["stories"], edition.stories):
        story["written_by"] = original.written_by
    return data


@app.get("/archive/{date}.json")
def archived_evidence(date: str):
    import json
    import re
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise HTTPException(404, "Unknown edition")
    path = config.ARCHIVE_DIR / f"{date}.json"
    if not path.is_file():
        raise HTTPException(404, "Unknown edition")
    return JSONResponse(json.loads(path.read_text()))


@app.get("/editions/", response_class=HTMLResponse)
def archive_index():
    from .render import render_archive_index
    return render_archive_index(_days(), config.BASE_URL, SAMPLE)


@app.get("/editions/{date}/", response_class=HTMLResponse)
def archived_edition(date: str):
    from .render import render_archived_edition
    return render_archived_edition(_snapshot(date), config.BASE_URL, _days())


@app.get("/editions/{date}/stories/{story_id}/", response_class=HTMLResponse)
def archived_story(date: str, story_id: int):
    from .render import render_archived_story, story_with_id
    snapshot = _snapshot(date)
    story = story_with_id(snapshot, story_id)
    if story is None:
        raise HTTPException(404, "Unknown story")
    return render_archived_story(snapshot, story, config.BASE_URL)


@app.get("/story-index.json")
def story_index():
    import json
    from .render import story_path
    from .db import editions, load_edition, load_extra
    result = {}
    conn = connect(config.DB_PATH)
    try:
        for date in editions(conn):
            for story in load_edition(conn, date):
                result[str(story.id)] = story_path(date, story.id)
            result.update({old: story_path(date, new) for old, new in load_extra(conn, date, "moved", {}).items()})
    finally:
        conn.close()
    for path in sorted(config.ARCHIVE_DIR.glob("????-??-??.json")):
        snapshot = json.loads(path.read_text())
        for story in snapshot.get("stories", []):
            if story.get("id") is not None:
                result[str(story["id"])] = story_path(snapshot["edition"], story["id"])
        result.update({old: story_path(snapshot["edition"], new) for old, new in snapshot.get("moved", {}).items()})
    return result
