"""Measure an MCP search on a fresh copy of the function, over a synthetic 30 days.

Everything is invented and repeatable. Each timing is a new node process with
nothing warmed up. That is this machine's time, not Cloudflare's CPU time.
"""
import argparse
import json
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from itertools import accumulate
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from standardedition import config, search_index
from standardedition.edition import _rubric

LAST_DAY = date(2026, 11, 4)
# Articles, stories and government records a day. The one archived real edition
# (2026-11-13) read 209 articles from 11 outlets and published 22 stories from
# one run, with 3.2 articles and 2.2 KB of fact checks each.
SIZES = {
    "25 outlets": {"outlets": 25, "agencies": 8, "stories": 60, "records": 40},
    "100 outlets": {"outlets": 100, "agencies": 20, "stories": 220, "records": 150},
}


def _words(rng, count):
    """Invented words, most used first."""
    starts, vowels, ends = "b br c d f g gr h j k l m n p pl r s st t tr v w".split(), "aeiou", "l m n nd r rt s st x".split()
    seen = {}
    while len(seen) < count:
        n = rng.choice([1, 2, 2, 3, 3])
        seen["".join(rng.choice(starts) + rng.choice(vowels) for _ in range(n)) + rng.choice(ends)] = True
    return list(seen)


def synthetic(outlets, agencies, stories, records, days=30, seed=7):
    """A research index and source list of the given size, in the shape research.build returns."""
    rng = random.Random(seed)
    words = _words(rng, 20000)
    # A few words are common and most are rare. This lists more stories per search word than the real edition did.
    weights = list(accumulate(1 / (i + 20) for i in range(len(words))))

    def text(n):
        return " ".join(rng.choices(words, cum_weights=weights, k=n)).capitalize()

    sources = {f"outlet-{i:03d}": {
        "name": f"{text(1)} Post {i}", "lean": ["left", "center", "right", "unrated"][i % 4],
        "type": ["national", "regional", "international", "wire"][i % 4], "role": "news", "weight": 1 + i % 3,
        "ratings": {"Example Ratings": "Center"},
        "rating_sources": {"Example Ratings": {"url": f"https://ratings.example/{i}", "checked": "2026-11-01"}},
    } for i in range(outlets)}
    agency = {f"agency-{i:02d}": {"name": f"Department {i}", "lean": "unrated", "type": "primary",
                                  "role": "statement" if i % 3 == 0 else "record", "weight": 1, "ratings": {},
                                  "rating_sources": {}} for i in range(agencies)}
    papers, offices = list(sources), list(agency)
    sources |= agency
    index = {"days": [], "stories": [], "records": [], "editions": {}}
    for offset in range(days):
        day = str(LAST_DAY - timedelta(days=offset))
        index["days"].append(day)
        index["editions"][day] = {"sources": sources, "feeds_down": rng.sample(papers, 2), "coverage_known": True,
                                  "collection_window": None, "records_complete": True}
        for i in range(1, stories + 1):
            count = min(outlets, int(rng.paretovariate(1)) + 1)
            headline, bullets = text(9), [text(24) for _ in range(3)]
            used = " ".join([headline, *bullets]).lower().split()  # outlets' headlines share the story's words
            index["stories"].append({
                "key": f"{day}-{i}", "id": i, "date": day, "headline": headline, "bullets": bullets,
                "topic": "politics", "day": 1, "thread_id": f"{day}-{i}", "written_by": "synthetic",
                "checks": [{"claim": text(24), "verdict": "supported", "evidence": text(30)} for _ in range(5)],
                "whats_next": None, "sides": {},
                "articles": [{"source_id": s, "title": " ".join(rng.sample(used, 11)).capitalize(), "url": f"https://{s}.example/{day}/{i}/{'-'.join(text(7).lower().split())}",
                              "published_at": f"{day}T{rng.randrange(24):02d}:{rng.randrange(60):02d}:00+00:00"}
                             for s in rng.sample(papers, count)],
            })
        for i in range(records):
            s = rng.choice(offices)
            covered = rng.random() < 0.2
            index["records"].append({
                "date": day, "published_at": f"{day}T{rng.randrange(24):02d}:{rng.randrange(60):02d}:00+00:00",
                "source_id": s, "source": sources[s], "role": sources[s]["role"], "title": text(14), "summary": text(45),
                "url": f"https://{s}.example/{day}/{i}", "story": f"{day}-{i + 1}" if covered else None,
                "story_headline": text(9) if covered else None, "outlets": rng.randrange(1, 9) if covered else 0})
    return index, {"rubric": _rubric(), "sources": sources}


def queries(index, sources):
    """Ordinary searches, and the most work the argument limits allow."""
    tally = {}
    for s in index["stories"]:
        for w in set(s["headline"].lower().split()):
            tally[w] = tally.get(w, 0) + 1
    common = sorted((w for w in tally if len(w) == 3), key=lambda w: (-tally[w], w))
    longest = " ".join(common)[:500].rsplit(" ", 1)[0]  # the most different words, each in the most stories
    middle = index["stories"][len(index["stories"]) // 2]
    seldom = min((r["title"].split()[3] for r in index["records"]), key=lambda w: abs(50 - sum(
        w in (r["title"] + " " + r["summary"]).split() for r in index["records"][::4]) * 4))
    in_records = {}
    for r in index["records"]:
        for w in set((r["title"] + " " + r["summary"]).lower().split()):
            in_records[w] = in_records.get(w, 0) + 1
    repeated = max(sorted(w for w in in_records if len(w) == 3), key=in_records.get)
    return {
        "coverage: a headline": ("search_coverage", {"query": middle["headline"]}),
        "coverage: a link": ("search_coverage", {"query": middle["articles"][0]["url"]}),
        "coverage: one common word, limit 20": ("search_coverage", {"query": common[0], "limit": 20}),
        "coverage: 500 characters of common words": ("search_coverage", {"query": longest, "limit": 20}),
        "records: a word": ("search_records", {"q": seldom}),
        "records: one common word, repeated": ("search_records", {"q": " ".join([repeated] * 500)[:500].rsplit(" ", 1)[0]}),
        "records: no filter": ("search_records", {}),
        "records: a scattered word, limit 50": ("search_records", {"q": seldom, "limit": 50}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=9)
    parser.add_argument("--ref", help="time functions/mcp.js and web/core.js from this git ref instead")
    parser.add_argument("--keep", type=Path, help="also leave the synthetic files here")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="standard-edition-search-") as temp:
        root = Path(temp)
        for name in ("functions/mcp.js", "web/core.js"):
            (root / name).parent.mkdir()
            (root / name).write_bytes(subprocess.check_output(["git", "show", f"{args.ref}:{name}"], cwd=config.ROOT)
                                      if args.ref else (config.ROOT / name).read_bytes())
        (root / "package.json").write_text('{"type": "module"}')
        for label, size in SIZES.items():
            index, sources = synthetic(**size)
            site = (args.keep or root) / label.replace(" ", "-")
            (site / "api/v1").mkdir(parents=True, exist_ok=True)
            (site / "api/v1/research.json").write_text(json.dumps(index, ensure_ascii=False))
            (site / "api/v1/sources.json").write_text(json.dumps(sources, ensure_ascii=False))
            files = search_index.write(site, index)
            print(f"\n{label}: {len(index['stories'])} stories, {len(index['records'])} records, "
                  f"{(site / 'api/v1/research.json').stat().st_size / 2**20:.1f} MiB research.json, "
                  f"{len(files)} search files of {sum(f.stat().st_size for f in files) / 2**20:.1f} MiB")
            print(f"{'median of ' + str(args.runs) + ' new processes':42}{'first ms':>9}{'worst':>7}{'cpu ms':>8}{'next ms':>9}{'reads':>7}{'KiB':>8}", flush=True)
            for what, (name, arguments) in queries(index, sources).items():
                runs = [json.loads(subprocess.check_output(
                    [shutil.which("node"), str(config.ROOT / "scripts" / "measure_search.mjs"), str(root / "functions/mcp.js"),
                     str(site), json.dumps({"name": name, "arguments": arguments})])) for _ in range(args.runs)]
                first, cpu, second = (statistics.median(r[k] for r in runs) for k in ("first", "cpu", "second"))
                print(f"{what:42}{first:9.1f}{max(r['first'] for r in runs):7.1f}{cpu:8.1f}{second:9.1f}"
                      f"{runs[0]['reads']:7}{runs[0]['loaded'] / 1024:8.0f}", flush=True)


if __name__ == "__main__":
    main()
