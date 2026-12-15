"""Check how articles are grouped into stories, on real news and without a writer.

    fetch   read every feed once and freeze the last 36 hours of articles
    sheet   list those articles, alike ones together, for a judge to label
    score   group them at several settings and score each against the labels

No model writes anything and no edition is stored, so it costs nothing. Keep the
output under data/, which Git ignores: the articles belong to their outlets.
docs/development.md shows a run.

Labels are a JSON file: the code on the sheet's first line, which ties them to those
articles, and the events. Articles are named by their number in the sheet:

    {"articles": "3f9c2a71b0de", "events": {"comet landing": {"same": [4, 17, 20], "related": [31]}}}

`same`     reports of this one event
`related`  a follow-up or neighbour that wouldn't make the story false if joined

An article nobody labeled is an event of its own. A group is judged
  right    every article is a `same` report of one event
  loose    the same, but counting `related` ones
  partly   an event is there, with a stray article or more
  wrong    no two outlets in it report one event
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from standardedition import config, rubric
from standardedition.cluster import WORDS, Grouping, best_available, cluster
from standardedition.db import Article
from standardedition.ingest import fetch_all
from standardedition.pipeline import cap_official
from standardedition.sources import Source, load_sources

EMBEDDING_SETTINGS = (0.50, 0.55, 0.60, 0.65, 0.70)
WORD_SETTINGS = (0.10, 0.14, 0.18)
VERDICTS = ("right", "loose", "partly", "wrong")


def outlets(group: list[Article], sources: dict[str, Source]) -> set[str]:
    return {a.source_id for a in group if sources[a.source_id].type != "primary"}


def groups_of(articles: list[Article], grouping: Grouping, sources: dict[str, Source]) -> list[list[Article]]:
    """The pipeline's grouping step."""
    official = frozenset(s.id for s in sources.values() if s.type == "primary")
    return cluster(articles, grouping, config.CLUSTER_WINDOW_HOURS, separate=official)


def written(groups: list[list[Article]], sources: dict[str, Source]) -> list[tuple[rubric.Score, list[Article]]]:
    """The groups the pipeline would hand to the writer, in the same order of checks."""
    scored = ((rubric.score(sources[a.source_id] for a in g), g) for g in cap_official(groups, sources))
    return [(sc, g) for sc, g in scored if rubric.is_candidate(sc) and not rubric.is_sports(g, sources)]


class Labels:
    def __init__(self, events: dict[str, dict[str, list[int]]], articles: list[Article]):
        for name, event in events.items():
            bad = [n for part in event.values() for n in part if not 0 <= n < len(articles)]
            if bad or set(event) - {"same", "related"}:
                raise ValueError(f"label {name!r}: unknown article numbers {bad} or parts {sorted(event)}")
        self.same = {name: {articles[n].key for n in e.get("same", [])} for name, e in events.items()}
        self.near = {name: self.same[name] | {articles[n].key for n in e.get("related", [])} for name, e in events.items()}

    def judge(self, group: list[Article]) -> str:
        keys = {a.key for a in group}
        if len(keys) == 1 or any(keys <= event for event in self.same.values()):
            return "right"
        if any(keys <= event for event in self.near.values()):
            return "loose"
        covered = (({a.source_id for a in group if a.key in event}) for event in self.near.values())
        return "partly" if any(len(ids) > 1 for ids in covered) else "wrong"

    def strays(self, group: list[Article]) -> list[Article]:
        """What doesn't belong, measured against the event most of the group reports."""
        best = max(self.near.values(), key=lambda e: len(e & {a.key for a in group}), default=set())
        return [a for a in group if a.key not in best]

    def missed(self, groups: list[list[Article]], sources: dict[str, Source]) -> tuple[list[str], list[str]]:
        """Events two or more outlets reported that this grouping (split, lost).
        Split: its reports are in several groups. Lost: no group has two of its outlets."""
        split, lost = [], []
        for name, event in self.same.items():
            parts = [p for p in ([a for a in g if a.key in event] for g in groups) if p]
            if len(outlets([a for p in parts for a in p], sources)) < 2:
                continue
            if len(parts) > 1:
                split.append(name)
            if all(len(outlets(p, sources)) < 2 for p in parts):
                lost.append(name)
        return split, lost


def measure(articles: list[Article], grouping: Grouping, sources: dict[str, Source], labels: Labels) -> dict:
    groups = groups_of(articles, grouping, sources)
    stories = written(groups, sources)
    multi = [(sc, g) for sc, g in stories if sc.outlets > 1]
    main = {t: [sc for sc, _ in stories if rubric.lane(sc, t) == "main"] for t in rubric.THRESHOLDS}
    blind = Counter(sc.leans[0] for sc, _ in stories if rubric.lane(sc) == "blindspot")
    verdicts = Counter(labels.judge(g) for _, g in multi)
    split, lost = labels.missed(groups, sources)
    return {
        "method": grouping.method, "threshold": grouping.threshold,
        "groups": len(groups), "multi_outlet": sum(len(outlets(g, sources)) > 1 for g in groups),
        "written": len(stories), "written_multi": len(multi),
        **{f"main_{t}": len(found) for t, found in main.items()},
        "three_sided": sum(len(sc.leans) == 3 for sc in main["standard"]),
        **{f"blind_{side}": blind[side] for side in rubric.SPECTRUM},
        **{v: verdicts[v] for v in VERDICTS}, "split": len(split), "lost": len(lost),
        "bad_groups": [{"verdict": labels.judge(g), "score": sc.total, "lane": rubric.lane(sc), "leans": sc.leans,
                        "titles": [f"{a.source_id}: {a.title}" for a in g],
                        "strays": [a.title for a in labels.strays(g)]}
                       for sc, g in multi if labels.judge(g) in ("partly", "wrong")],
        "split_events": split, "lost_events": lost,
    }


def settings(articles: list[Article]) -> list[Grouping]:
    """Every setting to compare. The model reads the articles once."""
    found = []
    for base, levels in ((best_available(), EMBEDDING_SETTINGS), (WORDS, WORD_SETTINGS)):
        if base is WORDS and levels is EMBEDDING_SETTINGS:
            raise SystemExit("The embedding model didn't load, so there's nothing to compare.")
        matrix = base.similarity(articles)
        found += [replace(base, threshold=t, similarity=lambda _, m=matrix: m.copy()) for t in levels]
    return found


def table(rows: list[dict]) -> str:
    columns = [k for k, v in rows[0].items() if not isinstance(v, list)]
    lines = ["| " + " | ".join(columns) + " |", "|" + " --- |" * len(columns)]
    return "\n".join(lines + ["| " + " | ".join(str(r[c]) for c in columns) + " |" for r in rows])


def sheet(articles: list[Article], similarity: np.ndarray) -> str:
    """Every article on a line, alike ones next to each other."""
    from scipy.cluster.hierarchy import leaves_list, linkage
    from scipy.spatial.distance import squareform
    distance = np.clip(1 - (similarity + similarity.T) / 2, 0, None)  # rounding can pass 1
    np.fill_diagonal(distance, 0)
    order = leaves_list(linkage(squareform(distance, checks=False), "average")) if len(articles) > 1 else range(len(articles))
    return "\n".join(f"{i} | {articles[i].source_id} | {articles[i].published_at[:16]} | {articles[i].title} | {articles[i].summary[:200]}"
                     for i in order)


def code(path: Path) -> str:
    """Names one set of frozen articles, so labels for another day can't be scored against it."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def load_labels(path: Path, articles: Path) -> dict:
    found = json.loads(Path(path).read_text())
    if found.get("articles") != code(articles):
        raise SystemExit(f"{path} isn't labels for {articles}, whose code is {code(articles)}. Make a new sheet and label that.")
    return found["events"]


def load_articles(path: Path) -> list[Article]:
    return [Article(**a) for a in json.loads(Path(path).read_text())]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("fetch", "sheet", "score"):
        s = sub.add_parser(name)
        s.add_argument("articles", type=Path, help="the frozen articles, as JSON")
        s.add_argument("--sources", type=Path, default=config.SOURCES_PATH)
    s.add_argument("labels", type=Path)
    s.add_argument("--out", type=Path, help="also write everything found, with headlines, as JSON")
    args = p.parse_args(argv)
    sources = load_sources(args.sources)

    if args.cmd == "fetch":
        now = datetime.now(timezone.utc)
        since = now - timedelta(hours=config.LOOKBACK_HOURS)
        fetched, health = fetch_all(sources, since)
        for h in health:
            if not h.ok:
                print(f"  source problem: {h.source_id}: {h.error}", file=sys.stderr)
        unique = {a.key: a for a in fetched if since <= a.published <= now}
        kept = sorted(unique.values(), key=lambda a: a.published_at)
        args.articles.parent.mkdir(parents=True, exist_ok=True)
        args.articles.write_text(json.dumps([asdict(a) for a in kept], indent=1))
        print(f"{len(kept)} articles from {since:%Y-%m-%d %H:%M} to {now:%Y-%m-%d %H:%M} UTC in {args.articles}")
        return 0

    articles = load_articles(args.articles)
    if args.cmd == "sheet":
        print(f"articles {code(args.articles)}")
        print(sheet(articles, best_available().similarity(articles)))
        return 0

    # Numbers in the labels point into the whole file, so labels come before any filter.
    labels = Labels(load_labels(args.labels, args.articles), articles)
    articles = [a for a in articles if a.source_id in sources]
    rows = [measure(articles, g, sources, labels) for g in settings(articles)]
    print(f"{len(articles)} articles from {len({a.source_id for a in articles})} sources\n\n{table(rows)}")
    if args.out:
        args.out.write_text(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
