"""Build an edition: ingest -> cluster -> join split events -> score -> rewrite -> store.

Usage:
    python -m standardedition.pipeline run                 # live feeds, a model if one is set up
    python -m standardedition.pipeline run --require-writer  # stop, writing nothing, unless the live keys are set
    python -m standardedition.pipeline run --fixtures      # demo edition from invented sample data
    python -m standardedition.pipeline run --fixtures --mock-llm
    python -m standardedition.pipeline check-feeds         # report which feeds work
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from . import config, elsewhere, outlets, rubric, same_event, threads
from .cluster import WORDS, Grouping, best_available, cluster
from .db import (
    Article, Story, articles_between, connect, editions, fill_summaries, load_edition, load_extra, now_iso, upsert_articles,
)
from .edition import Edition, story_contents
from .inputs import FixtureInputs, LiveInputs
from .overview import overviews
from .rewrite import ClaudeWriter, LocalWriter, MockWriter, load_banned, write_story
from .sources import load_sources


def edition_window(edition_date: str, lookback_hours: int) -> tuple[str, str]:
    d = date.fromisoformat(edition_date)
    end = datetime.combine(d, time(23, 59, 59), tzinfo=timezone.utc)
    start = end - timedelta(hours=lookback_hours)
    return start.isoformat(), end.isoformat()


def recall_feed_text(path: Path) -> dict[str, str]:
    """Outlets' feed summaries from the last run, by URL. Empty if there's no usable file."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def remember_feed_text(path: Path, articles: list[Article], official_ids: frozenset[str]) -> None:
    """Keep this window's feed summaries for the next run, and nothing older. Edition files
    don't hold them, and a busy feed drops an article within hours, so a later run would
    group and check it by its headline alone. This file is never published."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({a.url: a.summary for a in articles
                                if a.summary and a.source_id not in official_ids}, ensure_ascii=False))


def match_earlier(earlier: list[Story], groups: list[list]) -> tuple[dict[int, Story], list[Story]]:
    """Pair this run's groups with the stories an earlier run published for the
    same date, by the articles they share. Returns {group index: earlier story}
    and the earlier stories no group matched. Each story is used once, and the
    pair sharing the most articles wins."""
    pairs = []
    for i, group in enumerate(groups):
        keys = {a.key for a in group}
        for j, story in enumerate(earlier):
            shared = len(keys & {a.key for a in story.articles})
            if shared:
                pairs.append((shared, i, j))
    matched, used = {}, set()
    for _, i, j in sorted(pairs, key=lambda p: (-p[0], p[1], p[2])):
        if i not in matched and j not in used:
            matched[i] = earlier[j]
            used.add(j)
    return matched, [s for j, s in enumerate(earlier) if j not in used]


def find_moved(kept: list[Story], matched: dict[int, Story], groups: list[list]) -> dict[str, int]:
    """Stories an earlier run published whose reports are now mostly in a group that carries
    on another story, as {their id: that story's id}. Keeping one would publish the event
    twice, so it goes, and its link shows the other story (see export_static)."""
    moved = {}
    for i, story in matched.items():
        now = {a.key for a in groups[i]}
        moved.update({str(s.id): story.id for s in kept
                      if len(now & {a.key for a in s.articles}) * 2 > len(s.articles)})
    return moved


def pick_writer(mock: bool):
    if mock:
        return MockWriter(config.FIXTURE_REWRITES_PATH, config.FIXTURE_ARTICLES_PATH)
    if os.environ.get("SE_WRITER_URL"):
        if not os.environ.get("SE_WRITER_MODEL"):  # the name is published with every story
            raise SystemExit("SE_WRITER_URL is set, so SE_WRITER_MODEL must name the model.")
        return LocalWriter(os.environ["SE_WRITER_URL"], os.environ["SE_WRITER_MODEL"])
    if os.environ.get("ANTHROPIC_API_KEY"):
        return ClaudeWriter(config.MODEL)
    print("No SE_WRITER_URL or ANTHROPIC_API_KEY set: using the no-model fallback writer.")
    return None


def run_blockers(mock: bool, fixtures: bool) -> list[str]:
    """Why a run that must use a real writer can't go ahead. Empty if it can.
    Sample data needs no Congress key. FRED_API_KEY is optional: the ticker never blocks an edition."""
    blockers = []
    if mock:
        blockers.append("--mock-llm is not a real writer")
    if os.environ.get("SE_WRITER_URL"):
        if not os.environ.get("SE_WRITER_MODEL"):
            blockers.append("SE_WRITER_URL is set but SE_WRITER_MODEL is not")
    elif not os.environ.get("ANTHROPIC_API_KEY"):
        blockers.append("set ANTHROPIC_API_KEY or SE_WRITER_URL")
    if not fixtures and not os.environ.get("CONGRESS_API_KEY"):
        blockers.append("CONGRESS_API_KEY is not set")
    return blockers


def run(inputs, writer, db_path, edition_date: str, archive_dir=None, require_writer: bool = False,
        grouping: Grouping = WORDS, feed_text: Path | None = None) -> Edition:
    """Build, store and (with archive_dir) publish the edition for a date.
    `inputs` is a LiveInputs or FixtureInputs; `writer` is None for the fallback writer.
    With `require_writer`, stops before storing if the writer produced nothing: a bad
    key, an outage or a model that rejects the request all look like this.
    `feed_text` is a private file that carries feed summaries from run to run."""
    sources = inputs.sources
    conn = connect(db_path)
    banned = load_banned(config.BANNED_WORDS_PATH)
    style_guide = config.STYLE_GUIDE_PATH.read_text() if writer else ""

    # 1. Ingest
    start, end = edition_window(edition_date, config.LOOKBACK_HOURS)
    fetched, health = inputs.articles(datetime.fromisoformat(start))
    for h in health:
        if not h.ok:
            print(f"  source problem: {h.source_id}: {h.error}")
        elif h.error:
            print(f"  partial coverage: {h.source_id}: {h.error}")
        elif h.stale:
            print(f"  source looks stale: {h.source_id}: newest item {h.newest}")
    if feed_text:  # before the fetch is stored, so an article keeps the text it was first read with
        fill_summaries(conn, recall_feed_text(feed_text))
    added = upsert_articles(conn, fetched)
    print(f"Ingested {len(fetched)} articles ({added} new).")

    # 2. Cluster this edition's window
    articles = [a for a in articles_between(conn, start, end) if a.source_id in sources]
    official_ids = frozenset(sid for sid, s in sources.items() if s.type == "primary")
    if feed_text:
        remember_feed_text(feed_text, articles, official_ids)
    clusters = cluster(articles, grouping, config.CLUSTER_WINDOW_HOURS, separate=official_ids)
    print(f"{len(articles)} articles in window -> {len(clusters)} clusters, grouped by {grouping.method}.")

    # Join the groups that split one event. Everything below works from the joined groups,
    # so scores, coverage, the sports rule and records all agree with the stories.
    could_run = [g for g in cap_official(clusters, sources)
                 if rubric.is_candidate(rubric.score(sources[a.source_id] for a in g))]
    clusters, joins = same_event.join(clusters, could_run, sources, writer, load_extra(conn, edition_date, "joins"),
                                      config.CLUSTER_WINDOW_HOURS)
    for pair in joins["pairs"]:
        if pair["joined"]:
            print(f"  joined as one event: {' + '.join(pair['events'])}")
    for pair in joins["leftovers"]["pairs"]:
        if pair["joined"]:
            print(f"  report taken into a story that lacked its side: {' + '.join(pair['events'])}")

    # 3. Score; only write up clusters that pass the loosest reader setting
    stories, sports, candidates = [], [], []
    for group in cap_official(clusters, sources):
        sc = rubric.score(sources[a.source_id] for a in group)
        if not rubric.is_candidate(sc):
            continue
        if rubric.is_sports(group, sources):  # before the writer, so it costs nothing
            sports.append(group)
            print(f"  [{sc.total:.2f}] left out as sports: {group[0].title}  ({len(group)} articles)")
            continue
        candidates.append((sc, group))

    # A later run on the same date updates the edition; it doesn't start again.
    # A published story keeps its id, and so its link. It is written again only
    # when new reports have joined it, and it stays even if this run drops it.
    earlier = load_edition(conn, edition_date)
    published_before = story_contents(earlier) if edition_date in editions(conn) else None
    groups = [g for _, g in candidates]
    matched, kept = match_earlier(earlier, groups)
    now_in = find_moved(kept, matched, groups)
    kept = [s for s in kept if str(s.id) not in now_in]
    # One that moved in an earlier run may point at a story that moves in this one.
    moved = {old: now_in.get(str(new), new) for old, new in load_extra(conn, edition_date, "moved", {}).items()} | now_in
    written = []
    for i, (sc, group) in enumerate(candidates):
        before = matched.get(i)
        if (before and {a.key for a in before.articles} == {a.key for a in group}
                and (before.written_by != "fallback" or writer is None)):
            stories.append(before)
            print(f"  [{sc.total:.2f}] {before.headline}  (unchanged since the earlier run)")
            continue
        # 4. Rewrite
        draft = write_story(group, sources, banned, writer, style_guide)
        written.append(draft)
        stories.append(
            Story(
                id=before.id if before else None,
                edition_date=edition_date,
                headline=draft.headline,
                bullets=draft.bullets,
                whats_next=draft.whats_next,
                topic=draft.topic,
                region=draft.region,
                written_by=draft.written_by,
                articles=group,
                checks=draft.checks,
                sides=draft.sides,
            )
        )
        dropped = len(draft.checks.get("dropped", []))
        note = f", {dropped} dropped by the checks" if dropped else ""
        print(f"  [{sc.total:.2f}] {draft.headline}  ({len(group)} articles, {draft.written_by}{note})")

    for s in kept:
        print(f"  kept from the earlier run: {s.headline}")
    stories.extend(kept)

    if require_writer and written and all(d.written_by == "fallback" for d in written):
        raise SystemExit("Not storing the edition: every story used the fallback writer.")

    # 5. Follow developing stories from the previous edition
    linked = threads.link(conn, edition_date, stories, config.THREAD_SIMILARITY)
    if linked:
        print(f"{linked} stories continue from the previous edition.")

    # 6. Yesterday's market closes for the ticker (never blocks the edition)
    ticker, problems = inputs.markets()
    for p in problems:
        print(f"  ticker: {p}")
    print(f"Ticker: {len(ticker)} market closes.")

    # 7. Store, and write the public edition file
    edition = Edition(edition_date, stories, sources, ticker, [h.source_id for h in health if not h.ok])
    edition.joins, edition.moved = joins, moved
    edition.feeds_partial = [h.source_id for h in health if h.ok and h.error]
    edition.overviews = load_extra(conn, edition_date, "overviews", [])
    edition.collection_window = {"start": start, "end": end}
    # "Last updated" is when the stories last changed. A run that changes none of
    # them keeps the earlier time, even if that run recorded none.
    edition.updated_at = (load_extra(conn, edition_date, "updated_at")
                          if story_contents(stories) == published_before else now_iso())
    edition.save(conn, articles, clusters)
    # Did a side we'd call missing run it in a report outside the story? After saving, because it needs story ids.
    edition.set_elsewhere(conn, elsewhere.check(stories, articles, sources, writer, load_extra(conn, edition_date, "elsewhere"),
                                                grouping))
    found = [r["sure"] for reports in edition.separate.values() for r in reports]
    print(f"Other sides' reports outside their story: {sum(found)} found, {len(found) - sum(found)} we can't be sure of.")
    # The same question for each outlet missing from a story every side covered.
    edition.set_outlet_checks(conn, outlets.check(stories, articles, sources, writer, load_extra(conn, edition_date, "outlet_checks"),
                                                  grouping))
    found = [r["sure"] for e in edition.by_outlet["wide"] for r in e["elsewhere"]]
    print(f"Outlets' other reports of widely covered stories: {sum(found)} found, {len(found) - sum(found)} we can't be sure of.")
    # One summary for a subject that fills the news.
    edition.set_overviews(conn, overviews(stories, sources, banned, writer, style_guide, edition.overviews))
    for o in edition.overviews:
        print(f"  overview of {o['subject']}: {o['headline']}")
    print(f"Edition {edition_date}: {len(stories)} stories stored in {db_path}.")
    if archive_dir:
        path = edition.write_file(archive_dir, articles, clusters, writer.model if writer else "none (fallback writer)",
                                  writer.usage if writer else None, sports, grouping.record())
        print(f"Edition file written to {path}.")
    return edition


def cap_official(clusters, sources):
    """Official sources can publish dozens of items a day. Keep at most
    `max_items` of each one's items that no outlet covered (newest first);
    items that news outlets also covered are never dropped."""
    kept, seen = [], {}
    for group in sorted(clusters, key=lambda g: max(a.published_at for a in g), reverse=True):
        ids = {a.source_id for a in group}
        only = next(iter(ids)) if len(ids) == 1 else None
        src = sources.get(only) if only else None
        if src and src.type == "primary" and src.max_items:
            seen[only] = seen.get(only, 0) + 1
            if seen[only] > src.max_items:
                continue
        kept.append(group)
    # Restore the original order (biggest clusters first).
    order = {id(g): i for i, g in enumerate(clusters)}
    return sorted(kept, key=lambda g: order[id(g)])


def check_feeds(inputs) -> int:
    _, health = inputs.articles()
    width = max(len(h.source_id) for h in health)
    for h in health:
        if not h.ok:
            status = f"FAIL  {h.error}"
        else:
            status = f"OK    {h.items:3d} items" + (f", newest {h.newest}" if h.newest else "")
            if h.error:
                status += f"  PARTIAL: {h.error}"
            if h.stale:
                status += "  STALE: nothing new in 14+ days"
        print(f"{h.source_id:<{width}}  {status}")
    return 0 if all(h.ok and not h.error for h in health) else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="standardedition.pipeline")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="build an edition")
    r.add_argument("--fixtures", action="store_true", help="use invented sample data instead of live feeds")
    r.add_argument("--mock-llm", action="store_true", help="use canned example rewrites (demo)")
    r.add_argument("--require-writer", action="store_true",
                   help="exit with an error, writing nothing, if a real writer or a live key is missing")
    r.add_argument("--date", help="edition date, YYYY-MM-DD (default: today, UTC)")
    r.add_argument("--db", default=str(config.DB_PATH))
    r.add_argument("--archive", help="folder for the edition file (default: archive/; none with --fixtures)")
    r.add_argument("--no-archive", action="store_true", help="don't write the edition file")
    sub.add_parser("check-feeds", help="test every feed in sources.yaml")
    args = p.parse_args(argv)
    if args.cmd == "check-feeds":
        return check_feeds(LiveInputs(load_sources(config.SOURCES_PATH)))
    if args.require_writer:
        blockers = run_blockers(args.mock_llm, args.fixtures)
        if blockers:
            print("Not building the edition: " + "; ".join(blockers) + ".", file=sys.stderr)
            return 1
    sources = load_sources(config.sources_path(args.fixtures))
    inputs = FixtureInputs(sources) if args.fixtures else LiveInputs(sources)
    archive_dir = args.archive or (None if args.fixtures else str(config.ARCHIVE_DIR))
    run(inputs, pick_writer(args.mock_llm), args.db, args.date or datetime.now(timezone.utc).date().isoformat(),
        None if args.no_archive else archive_dir, args.require_writer,
        WORDS if args.fixtures else best_available(),
        None if args.fixtures else config.FEED_TEXT_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
