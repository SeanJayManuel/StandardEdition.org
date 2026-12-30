"""One day's edition, and the only module that knows its shape.

The pipeline builds an Edition and saves it. From there it has three forms:
the database (a local cache), the edition file (archive/YYYY-MM-DD.json, the
project's storage) and the page data (edition.json, which web/core.js and
web/app.js read). All three are written and read here.

An edition file holds everything needed to check or reproduce an edition:
  - the rubric (version, weights, thresholds) and hashes of the style guide
    and banned-word list in force that day
  - every source with its lean, weight and role
  - every article read in the edition window: its outlet, headline, link and time.
    An outlet's own feed summary is left blank, because that text isn't ours to
    republish. Government sources keep theirs
  - how articles were grouped into stories, each story's id, score parts and
    fact-check log, and which writer produced it
  - which groups were joined as one event and on what basis, under
    `editorial.grouping.joins`, and published stories that went into another, as `moved`
  - other sides' reports of a story that grouping left out of it, as `elsewhere`
  - other reports by outlets that a widely covered story lacks, as `outlet_checks`
  - the summary, fact-check log and branches of each subject that filled the news, as `overviews`
  - what the rules left out, and the rule that did it, under `left_out`
  - when the stories last changed, as `updated_at`, and when the latest run
    wrote the file, as `generated_at`

Edition files are committed to the repo and published on the site (/archive/).
`restore` rebuilds the database from them.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import config, db, elsewhere, ledger, outlets, rubric, threads
from .db import Article, Story
from .reposts import reposts
from .sources import Source
from .subjects import subjects
from .topics import LEGACY, TOPIC_DESCRIPTIONS, TOPICS

# 4 leaves outlets' feed summaries blank; 3 added article action identities and collection context. Reads 1 to 3.
FORMAT = 4


class NoEdition(LookupError):
    """The database has no edition, or none for the date asked for."""


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def _rubric() -> dict:
    return {
        "version": rubric.VERSION, "weights": rubric.WEIGHTS, "thresholds": rubric.THRESHOLDS,
        "coverage_cap": rubric.COVERAGE_CAP, "min_outlets": rubric.MIN_OUTLETS, "spotlight": rubric.SPOTLIGHT,
        "blindspot_outlets": rubric.BLINDSPOT_OUTLETS,
    }


def _by_month(days: Iterable[str]) -> dict[str, list[int]]:
    """Dates as {"2026-11": [4, 3]}, newest first. Years of them stay small in the page."""
    months: dict[str, list[int]] = {}
    for day in sorted(days, reverse=True):
        months.setdefault(day[:7], []).append(int(day[8:]))
    return months


def _page_articles(articles: list[Article], copies: dict[str, str]) -> list[dict]:
    source = {a.url: a.source_id for a in articles}
    return [{"source_id": a.source_id, "title": a.title, "url": a.url, "published_at": a.published_at,
             "copy_of": source.get(copies.get(a.url))} for a in articles]


def article_record(a: Article, sources: dict) -> dict:
    """What's kept and published about an article. `sources` is the edition's source records.
    Only a government source's summary is included; an outlet's is its own text."""
    official = sources.get(a.source_id, {}).get("type") == "primary"
    return {"key": a.key, "source_id": a.source_id, "url": a.url, "event_id": a.event_id,
            "title": a.title, "summary": a.summary if official else "", "published_at": a.published_at}


def _find_reposts(stories: list[Story], earlier: dict[int, set[str]], known: dict) -> dict:
    """Each story's repeated reports, as {story id: {url: the url it repeats}}.

    Finding them needs feed summaries, which a restored article may not have. So what an
    earlier run found (`known`, for the story urls in `earlier`) stands while a story's
    articles are the same. If they changed and some text is missing, only the articles
    that are new to the story, or whose original left it, are judged again."""
    out = {}
    for s in stories:
        urls, before, marks = {a.url for a in s.articles}, earlier.get(s.id, set()), known.get(str(s.id), {})
        if urls == before:
            out[str(s.id)] = marks
            continue
        found = {url: first.url for url, first in reposts(s.articles).items()}
        if not all(a.summary for a in s.articles):
            for url in urls & before:
                if marks.get(url, url) in urls:  # its original, or itself, is still here
                    found.pop(url, None)
                    found.update({url: marks[url]} if url in marks else {})
        out[str(s.id)] = dict(sorted(found.items()))
    return out


def _record_coverage(clusters: list[list[Article]], sources: dict) -> dict:
    coverage = {}
    for group in clusters:
        ran = {a.source_id for a in group if sources.get(a.source_id, {}).get("type") not in (None, "primary")}
        for a in group:
            if sources.get(a.source_id, {}).get("type") == "primary":
                coverage[a.key] = len(ran)
    return coverage


def sources_from_records(records: dict) -> dict[str, Source]:
    """A historical display snapshot, never used to fetch current feeds."""
    return {sid: Source(id=sid, url="", **{k: v for k, v in item.items()
            if k in {"name", "lean", "type", "role", "weight", "ratings", "rating_sources", "owner"}})
            for sid, item in records.items()}


def story_contents(stories: list[Story]) -> list[tuple]:
    """Each story's text and reports, in one order, so two runs can be compared."""
    return sorted((s.id or 0, s.headline, json.dumps([s.bullets, s.whats_next, s.topic, s.sides], sort_keys=True),
                   sorted(a.key for a in s.articles)) for s in stories)


def _sources(sources: dict[str, Source]) -> dict:
    return {sid: s.record() for sid, s in sources.items()}


@dataclass
class Edition:
    date: str
    stories: list[Story]
    sources: dict[str, Source]
    markets: list[dict] = field(default_factory=list)
    feeds_down: list[str] = field(default_factory=list)  # sources we couldn't read that day

    collection_window: dict | None = None
    coverage_known: bool = True
    updated_at: str | None = None  # when the stories last changed; None if that wasn't recorded
    reposts: dict = field(default_factory=dict)  # set by save(), because it needs story ids
    joins: dict | None = None  # which groups were joined as one event, and why (same_event.py)
    # Published stories that were later joined into another, as {old id: id of the story that
    # has its reports now}. The old link shows that story.
    moved: dict[str, int] = field(default_factory=dict)
    # A headline, summary and branches for each subject that fills the news (overview.py)
    overviews: list[dict] = field(default_factory=list)
    # Which missing sides ran a story in a separate report, what was asked and answered (elsewhere.py)
    elsewhere: dict | None = None
    separate: dict[int, list[dict]] = field(default_factory=dict)  # those reports, as {story id: reports}
    # Which outlets ran what every side covered, what was asked and answered (outlets.py)
    outlet_checks: dict | None = None
    by_outlet: dict = field(default_factory=lambda: {"wide": [], "quiet": [], "checked": False})  # what the page shows of it
    # Sources with several feeds, one of which failed. None if that wasn't recorded.
    feeds_partial: list[str] | None = None

    @classmethod
    def load(cls, conn, sources: dict[str, Source], date: str | None = None) -> "Edition":
        """The edition for `date`, or the latest one."""
        dates = db.editions(conn)
        if not dates:
            raise NoEdition("No editions yet. Run: python -m standardedition.pipeline run")
        date = date or dates[0]
        if date not in dates:
            raise NoEdition(f"No edition for {date}")
        snapshot, down = db.load_extra(conn, date, "sources"), db.load_extra(conn, date, "feeds_down")
        stories, marks = db.load_edition(conn, date), db.load_extra(conn, date, "reposts")
        # Today's owners say nothing about an edition that kept no source list.
        listed = sources_from_records(snapshot) if snapshot is not None else \
            {sid: replace(s, owner=None) for sid, s in sources.items()}
        return cls(date, stories, listed,
                   db.load_extra(conn, date, "markets", []), down or [],
                   db.load_extra(conn, date, "collection_window"), snapshot is not None and down is not None,
                   feeds_partial=db.load_extra(conn, date, "feeds_partial"),
                   updated_at=db.load_extra(conn, date, "updated_at"),
                   reposts=marks if marks is not None else _find_reposts(stories, {}, {}),
                   joins=db.load_extra(conn, date, "joins"), moved=db.load_extra(conn, date, "moved", {}),
                   overviews=db.load_extra(conn, date, "overviews", []), elsewhere=db.load_extra(conn, date, "elsewhere"),
                   separate=elsewhere.for_day(conn, date, stories, listed),
                   outlet_checks=db.load_extra(conn, date, "outlet_checks"), by_outlet=outlets.for_day(conn, date, stories, listed))

    def save(self, conn, articles: list[Article] | None = None, clusters: list[list[Article]] | None = None) -> None:
        """Store it, replacing any earlier run for the same date. Sets story ids."""
        known = db.load_extra(conn, self.date, "reposts")
        earlier = {s.id: {a.url for a in s.articles} for s in db.load_edition(conn, self.date)} if known is not None else {}
        db.save_extra(conn, self.date, "moved", self.moved)  # first, so no new story is given one of these ids
        db.replace_edition(conn, self.date, self.stories)
        self.reposts = _find_reposts(self.stories, earlier, known or {})
        db.save_extra(conn, self.date, "reposts", self.reposts)
        db.save_extra(conn, self.date, "markets", self.markets)
        db.save_extra(conn, self.date, "feeds_down", self.feeds_down)
        db.save_extra(conn, self.date, "feeds_partial", self.feeds_partial)
        db.save_extra(conn, self.date, "sources", _sources(self.sources))
        db.save_extra(conn, self.date, "collection_window", self.collection_window)
        db.save_extra(conn, self.date, "updated_at", self.updated_at)
        db.save_extra(conn, self.date, "joins", self.joins)
        if articles is not None:
            db.save_extra(conn, self.date, "articles", [article_record(a, _sources(self.sources)) for a in articles])
        if clusters is not None:
            db.save_extra(conn, self.date, "record_coverage", _record_coverage(clusters, _sources(self.sources)))

    def set_overviews(self, conn, overviews: list[dict]) -> None:
        self.overviews = overviews
        db.save_extra(conn, self.date, "overviews", overviews)

    def set_elsewhere(self, conn, record: dict) -> None:
        """Needs a saved edition, for its story ids and the day's articles."""
        self.elsewhere = record
        db.save_extra(conn, self.date, "elsewhere", record)
        self.separate = elsewhere.for_day(conn, self.date, self.stories, self.sources)

    def set_outlet_checks(self, conn, record: dict) -> None:
        """Needs a saved edition, like `set_elsewhere`."""
        self.outlet_checks = record
        db.save_extra(conn, self.date, "outlet_checks", record)
        self.by_outlet = outlets.for_day(conn, self.date, self.stories, self.sources)

    def page_data(self, base_url: str, sample: bool = False, data_url: str | None = None,
                  corrections: list[dict] | None = None, research_url: str | None = None,
                  research: dict | None = None, days: Iterable[str] = ()) -> dict:
        """What the reader page and the feed function work from.
        `days` are the dates that have a page of their own."""
        related = threads.related(self.stories, self.sources)
        about = subjects(self.stories)
        return {
            "edition": self.date,
            "updated_at": self.updated_at,
            "published_days": _by_month(days),
            "sample": sample,
            "base_url": base_url,
            "repo_url": config.REPO_URL,
            "contact_email": config.CONTACT_EMAIL,
            "data_url": data_url,
            "corrections": corrections or [],
            "ledger": ledger.load(),
            "markets": self.markets,
            "feeds_down": self.feeds_down,
            "feeds_partial": self.feeds_partial,
            "collection_window": self.collection_window,
            "coverage_known": self.coverage_known,
            "research_url": research_url,
            "research": research,
            "rubric": _rubric(),
            "topics": TOPICS,
            "topic_descriptions": TOPIC_DESCRIPTIONS,
            "topic_aliases": LEGACY,
            "sources": _sources(self.sources),
            "moved": self.moved,
            "overviews": [{k: o[k] for k in ("subject", "headline", "bullets", "written_by", "branches")} for o in self.overviews],
            "wide": self.by_outlet["wide"],
            "quiet": self.by_outlet["quiet"],
            "outlets_checked": self.by_outlet["checked"],
            "stories": [
                {
                    "id": s.id,
                    "headline": s.headline,
                    "bullets": s.bullets,
                    "whats_next": s.whats_next,
                    "topic": s.topic,
                    "checks": s.checks,
                    "written_by": s.written_by,
                    "day": s.day,
                    "sides": s.sides,
                    "related": related[s.id],
                    "subjects": about[s.id],
                    "elsewhere": self.separate.get(s.id, []),
                    "articles": _page_articles(s.articles, self.reposts.get(str(s.id), {})),
                }
                for s in self.stories
            ],
        }

    def public_sources(self) -> dict:
        """The outlets and the rubric, as edition files hold them."""
        return {"rubric": _rubric(), "sources": _sources(self.sources)}

    def _left_out(self, sports: list[list[Article]]) -> dict:
        """Groups that passed the score and were not written, and why."""
        return {"sports": {
            "rule": {"outlets_in_sections": "more than half", "official_source": "never left out",
                     "sections": list(rubric.SPORTS_SECTIONS), "keep_words": list(rubric.HARD_NEWS_WORDS)},
            "groups": [
                {
                    "titles": [a.title for a in g],
                    "articles": [a.url for a in g],
                    "from_sports_sections": [a.url for a in g if rubric.in_sports_section(a.url)],
                    "score": rubric.score(self.sources[a.source_id] for a in g).to_dict(),
                }
                for g in sports
            ],
        }}

    def file_data(self, articles: list[Article], clusters: list[list[Article]], model: str,
                  usage: dict | None = None, sports: list[list[Article]] = (), grouping: dict | None = None) -> dict:
        """The public record of the run. Needs saved stories, for their ids."""
        return {
            "format": FORMAT,
            "edition": self.date,
            "generated_at": db.now_iso(),
            "updated_at": self.updated_at,
            "rubric": _rubric(),
            "editorial": {
                "style_guide_sha256": _sha(config.STYLE_GUIDE_PATH),
                "banned_words_sha256": _sha(config.BANNED_WORDS_PATH),
                "model": model,
                "usage": usage,  # input and output tokens across the run; null if no model reported any
                # How articles were grouped: method, model and threshold, and the groups joined after that.
                "grouping": {**grouping, "joins": self.joins} if grouping else None,
            },
            "sources": _sources(self.sources),
            "articles": [article_record(a, _sources(self.sources)) for a in articles],
            "clusters": [[a.key for a in g] for g in clusters],
            "collection_window": self.collection_window,
            "left_out": self._left_out(sports),
            "feeds_down": self.feeds_down,
            "feeds_partial": self.feeds_partial,
            "markets": self.markets,
            "moved": self.moved,
            "overviews": self.overviews,
            "elsewhere": self.elsewhere,
            "outlet_checks": self.outlet_checks,
            "stories": [
                {
                    "id": s.id,
                    "headline": s.headline, "bullets": s.bullets, "whats_next": s.whats_next,
                    "topic": s.topic, "region": s.region, "written_by": s.written_by,
                    "checks": s.checks, "thread_id": s.thread_id, "day": s.day, "sides": s.sides,
                    "articles": [a.key for a in s.articles],
                    "reposts": self.reposts.get(str(s.id), {}),
                    "score": rubric.score(self.sources[a.source_id] for a in s.articles
                                          if a.source_id in self.sources).to_dict(),
                }
                for s in self.stories
            ],
        }

    def write_file(self, directory: Path, articles: list[Article], clusters: list[list[Article]], model: str,
                   usage: dict | None = None, sports: list[list[Article]] = (), grouping: dict | None = None) -> Path:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{self.date}.json"
        path.write_text(json.dumps(self.file_data(articles, clusters, model, usage, sports, grouping), ensure_ascii=False, indent=1))
        return path


def _restore_file(conn, data: dict) -> None:
    if data.get("format", 1) > FORMAT:
        raise ValueError(f"edition {data['edition']} has format {data['format']}; this code reads up to {FORMAT}")
    by_key = {}
    for raw in data["articles"]:
        a = Article(raw["source_id"], raw["url"], raw["title"], raw["summary"], raw["published_at"],
                    event_id=raw.get("event_id", ""))
        by_key[raw.get("key", raw["url"])] = a
    db.upsert_articles(conn, list(by_key.values()))
    for a in by_key.values():
        a.id = conn.execute("SELECT id FROM articles WHERE url=? AND event_id=?",
                            (a.url, a.event_id)).fetchone()[0]
    stories = [
        Story(
            edition_date=data["edition"],
            headline=s["headline"],
            bullets=s["bullets"],
            whats_next=s["whats_next"],
            topic=s["topic"],
            region=s["region"],
            written_by=s["written_by"],
            articles=[by_key[key] for key in s["articles"] if key in by_key],
            id=s.get("id"),
            checks=s.get("checks", {}),
            thread_id=s.get("thread_id"),
            day=s.get("day", 1),
            sides=s.get("sides", {}),
        )
        for s in data["stories"]
    ]
    db.save_extra(conn, data["edition"], "moved", data.get("moved", {}))
    db.replace_edition(conn, data["edition"], stories)
    db.save_extra(conn, data["edition"], "overviews", data.get("overviews", []))
    db.save_extra(conn, data["edition"], "elsewhere", data.get("elsewhere"))
    db.save_extra(conn, data["edition"], "outlet_checks", data.get("outlet_checks"))
    # A second run the same day needs the first one's joins.
    grouping = (data.get("editorial") or {}).get("grouping") or {}
    db.save_extra(conn, data["edition"], "joins", grouping.get("joins"))
    db.save_extra(conn, data["edition"], "markets", data.get("markets", []))
    # Older files don't have it. That's saved as unknown, which isn't the same as none.
    db.save_extra(conn, data["edition"], "feeds_down", data.get("feeds_down"))
    db.save_extra(conn, data["edition"], "feeds_partial", data.get("feeds_partial"))
    if "sources" in data:
        db.save_extra(conn, data["edition"], "sources", data["sources"])
    db.save_extra(conn, data["edition"], "articles",
                  [article_record(a, data.get("sources", {})) for a in by_key.values()])
    # As published. Files from before the field was added hold the text to work them out from.
    found = _find_reposts(stories, {}, {})
    db.save_extra(conn, data["edition"], "reposts",
                  {str(s.id): raw.get("reposts", found[str(s.id)]) for s, raw in zip(stories, data["stories"])})
    db.save_extra(conn, data["edition"], "collection_window", data.get("collection_window"))
    db.save_extra(conn, data["edition"], "updated_at", data.get("updated_at"))
    if "clusters" in data:
        groups = [[by_key[key] for key in group if key in by_key] for group in data["clusters"]]
        db.save_extra(conn, data["edition"], "record_coverage", _record_coverage(groups, data.get("sources", {})))


def restore(directory: Path, db_path: Path) -> int:
    """Rebuild the database from edition files, oldest first. Returns editions restored."""
    conn = db.connect(db_path)
    files = sorted(Path(directory).glob("*.json"))
    for f in files:
        _restore_file(conn, json.loads(f.read_text()))
    conn.close()
    return len(files)
