"""Historical research with edition-specific source and availability context.

Records are indexed from all ingested edition inputs, independently of whether
selection wrote a summary. Absence from a feed is never evidence of noncoverage
when the historical source/health snapshot is unavailable.
"""
from __future__ import annotations

from . import elsewhere
from .db import editions, load_edition, load_extra
from .edition import article_record, sources_from_records
from .sources import Source

DAYS = 30


def build(conn, sources: dict[str, Source], days: int = DAYS) -> dict:
    dates = editions(conn)[:days]
    stories, records, contexts = [], [], {}
    seen_records = set()
    for d in dates:
        snapshot = load_extra(conn, d, "sources")
        down = load_extra(conn, d, "feeds_down")
        # Editions from before failed feeds were recorded can't show a side was read.
        known = snapshot is not None and down is not None
        # Without a saved source list, today's owners would be a guess about the past.
        historical = snapshot if snapshot is not None else {sid: {**src.record(), "owner": None} for sid, src in sources.items()}
        contexts[d] = {"sources": historical, "feeds_down": down or [],
                       "coverage_known": known, "collection_window": load_extra(conn, d, "collection_window")}
        record_coverage = load_extra(conn, d, "record_coverage", {})
        associations, attached = {}, {}
        day = load_edition(conn, d)
        separate = elsewhere.for_day(conn, d, day, sources_from_records(historical))
        for s in day:
            key = f"{d}-{s.id}"
            arts = s.articles
            outlet_ids = {a.source_id for a in arts if historical.get(a.source_id, {}).get("type") not in (None, "primary")}
            stories.append({
                "key": key, "id": s.id, "date": d, "headline": s.headline, "bullets": s.bullets,
                "topic": s.topic, "day": s.day, "thread_id": s.thread_id, "written_by": s.written_by,
                "checks": s.checks, "whats_next": s.whats_next, "sides": s.sides,
                "articles": [{"source_id": a.source_id, "title": a.title, "url": a.url,
                              "published_at": a.published_at} for a in arts],
                "elsewhere": separate.get(s.id, []),
            })
            for a in arts:
                attached[a.key] = article_record(a, historical)
                associations[a.key] = {"story": key, "story_headline": s.headline, "outlets": len(outlet_ids)}
        inputs = load_extra(conn, d, "articles")
        # Legacy caches cannot reconstruct unselected inputs. Retain attached
        # records and expose corpus completeness instead of inventing evidence.
        contexts[d]["records_complete"] = inputs is not None
        for a in inputs if inputs is not None else attached.values():
            src = historical.get(a["source_id"], {})
            identity = (a["source_id"], a["url"], a.get("event_id", ""))
            if src.get("type") != "primary" or identity in seen_records:
                continue
            seen_records.add(identity)
            article_key = a.get("key", a["url"])
            association = associations.get(article_key, {"story": None, "story_headline": None,
                                                         "outlets": record_coverage.get(article_key, 0)})
            records.append({
                "date": d, "published_at": a["published_at"], "source_id": a["source_id"],
                "source": src, "role": src.get("role"), "title": a["title"],
                "summary": a["summary"], "url": a["url"],
                **association,
            })
    return {"days": dates, "stories": stories, "records": records, "editions": contexts}
