"""The split search files: the MCP function must answer exactly as it did when it
read the whole research index, and within Cloudflare's limits."""

import json
import random
import shutil
import subprocess

import pytest

from scripts.measure_search import synthetic
from standardedition import config, search_index
from standardedition.edition import _rubric

NODE = shutil.which("node")
# The last few are words every JavaScript object "has", and the word a missing story headline leaves behind.
WORDS = ("water budget judge court senate tariff harbor bridge school ruling vote storm ferry union wages 4.1 2026 "
         "café naïve 東京 the of and new constructor toString __proto__ hasOwnProperty null undefined").split()


def tangled(seed=3):
    """Few words and many stories, so most matches tie; links with odd endings; sources that come and go."""
    rng = random.Random(seed)

    def text(n):
        return " ".join(rng.choices(WORDS, k=n))

    def source(i, weight=1):
        return {"name": f"Outlet {i} “Ünique”", "lean": ["left", "center", "right", "unrated"][i % 4], "type": ["national", "wire"][i % 2],
                "role": "news", "weight": weight, "ratings": {}, "rating_sources": {}}

    current = {f"outlet-{i}": source(i) for i in range(9)}
    current |= {f"agency-{i}": {**source(i), "type": "primary", "lean": "unrated", "role": ["record", "statement"][i % 2]} for i in range(3)}
    links = [f"https://news.example/{w}/{n}{end}" for w in ("water-bill", "a\tb", "東京", "Court") for n in range(4)
             for end in ("", "/", "//", "?q=1", "#top")]
    index = {"days": [], "stories": [], "records": [], "editions": {}}
    for offset in range(12):
        day = f"2026-11-{20 - offset:02d}"
        then = {k: {**v, "weight": 1 + (offset > 5)} for k, v in current.items() if k != f"outlet-{offset}"}
        index["days"].append(day)
        index["editions"][day] = {"sources": then | ({"gone": source(40)} if offset > 8 else {}), "coverage_known": offset % 4 != 3,
                                  "feeds_down": rng.sample(list(current), offset % 3), "collection_window": None, "records_complete": True}
        for i in range(rng.choice([0, 1, 25, 70])):
            index["stories"].append({
                "key": f"{day}-{i}", "id": i, "date": day, "headline": text(rng.randrange(1, 6)), "day": 1 + i % 3, "checks": [],
                "bullets": [text(rng.randrange(0, 5)) for _ in range(rng.randrange(0, 3))], "thread_id": None, "topic": "politics",
                "articles": [{"source_id": s, "title": text(3), "url": rng.choice(links), "published_at": f"{day}T01:00:00+00:00"}
                             for s in rng.sample([*current, "gone"], rng.randrange(0, 5))]})
        for i in range(rng.choice([0, 9, 30])):
            s = f"agency-{rng.randrange(3)}"
            index["records"].append({
                "date": day, "published_at": f"{day}T0{rng.randrange(3)}:00:00+00:00", "source_id": s, "source": then.get(s, {}),
                "role": current[s]["role"], "title": text(3) + "\nsecond line", "summary": text(rng.randrange(0, 6)), "url": rng.choice(links),
                "story": None, "story_headline": rng.choice([None, text(3)]), "outlets": rng.choice([0, 0, 2])})
    return index, {"rubric": _rubric(), "sources": current}, links


def publish(folder, index, sources):
    (folder / "api/v1").mkdir(parents=True)
    (folder / "api/v1/research.json").write_text(json.dumps(index))
    (folder / "api/v1/sources.json").write_text(json.dumps(sources))
    search_index.write(folder, index)
    (folder / "package.json").write_text('{"type": "module"}')
    for name in ("functions/mcp.js", "web/core.js"):
        (folder / name).parent.mkdir()
        shutil.copy(config.ROOT / name, folder / name)
    return folder


def compare(folder, calls):
    done = subprocess.run([NODE, str(config.ROOT / "tests" / "search_reference.mjs"), str(folder / "functions/mcp.js"), str(folder)],
                          input=json.dumps(calls), capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_answers_match_a_search_of_the_whole_index(tmp_path):
    index, sources, links = tangled()
    rng = random.Random(11)
    for s in index["stories"][::3]:  # some have another side's report outside the story
        s["elsewhere"] = [{**a, "sure": n % 2 == 0} for n, a in enumerate(index["stories"][-1]["articles"])]
    folder = publish(tmp_path / "site", index, sources)
    calls = [["search_coverage", {"query": q}] for q in
             ["   ", "the of and", "null", "undefined", "constructor", "__proto__", "!!", "https://", "https://news.example/",
              "https://news.example/2026/water/court.html", " HTTPS://news.example/water-bill/0 ", "x" * 500, "\ud83d", "\n", "\t", "~"]]
    calls += [["search_coverage", {"query": link, "limit": 1}] for link in links]
    calls += [["search_coverage", {"query": " ".join(rng.choices([*WORDS, "absent", "waters", "COURT"], k=rng.randrange(1, 9))),
                                   "limit": rng.randrange(1, 21)}] for _ in range(400)]
    for _ in range(400):
        choices = {"q": " ".join(rng.choices(WORDS, k=rng.randrange(1, 4))), "source": f"agency-{rng.randrange(4)}",
                   "role": rng.choice(["record", "statement"]), "uncovered": rng.random() < 0.5,
                   "from": f"2026-11-{rng.randrange(8, 22):02d}", "to": f"2026-11-{rng.randrange(8, 22):02d}", "limit": rng.randrange(1, 51)}
        calls.append(["search_records", {k: v for k, v in choices.items() if rng.random() < 0.4}])
    calls += [["search_records", {"q": q}] for q in ["the", " ", "null", "constructor", "second line"]]
    out = compare(folder, calls)
    assert out["different"] == []
    # The comparison only means something if it covered every kind of answer.
    assert set(out["found"]) == {"empty none", "link some", "words some", "words none", "records some", "records none"}
    assert min(out["found"][k] for k in ("link some", "words some", "records some")) >= 50


def test_the_largest_searches_stay_within_the_subrequest_limit(tmp_path):
    """The free plan allows 50 a request. Each call here starts with nothing read."""
    index, sources = synthetic(outlets=25, agencies=4, stories=60, records=60)
    # Words from all over the alphabet, so reading a known link's words too would take every word file.
    used = sorted({w for s in index["stories"][:300] for w in s["headline"].lower().split()})
    wordy = "-".join(used[:: len(used) // 60 + 1])[:400]
    daily, everywhere = f"https://agency.example/daily/{wordy}", f"https://agency.example/everywhere/{wordy}"
    for n, s in enumerate(index["stories"]):  # one official page, cited once a day, and one cited all the time
        for url in [daily] * (s["id"] == 7) + [everywhere] * (n % 30 == 0):
            s["articles"].append({**s["articles"][0], "url": url})
    folder = publish(tmp_path / "site", index, sources)
    short = sorted({w for s in index["stories"] for w in s["headline"].lower().split() if len(w) == 3})
    everything = " ".join(short[:: max(1, len(short) // 120)])[:500]
    calls = [["search_coverage", {"query": everything, "limit": 20}],
             ["search_coverage", {"query": "https://x.example/" + everything.replace(" ", "-")[:480], "limit": 20}],
             *[["search_coverage", {"query": w, "limit": 20}] for w in short[:8]],
             ["search_coverage", {"query": index["stories"][700]["headline"], "limit": 20}],
             ["search_coverage", {"query": daily}], ["search_coverage", {"query": everywhere}],
             *[["search_records", {"q": w, "limit": 50}] for w in short[:8]], ["search_records", {}]]
    out = compare(folder, calls)
    assert out["different"] == []
    assert 18 <= out["reads"] <= 43 < 50
    assert "/api/v1/research.json" not in out["paths"]  # the file that can't be read in 10 ms
    # Why that holds at any size: at most this many files of each kind can be asked for at once.
    names = [f.name for f in (folder / "internal/search").iterdir()]
    for start, most in {"story-words-": 16, "story-links-": 16, "record-words-": 8, "records-": 32}.items():
        assert 0 < sum(n.startswith(start) for n in names) <= most


def test_files_are_repeatable_and_replace_an_earlier_export(tmp_path):
    index, _, _ = tangled()
    first = {p.name: p.read_bytes() for p in search_index.write(tmp_path / "a", index)}
    (tmp_path / "b/internal/search").mkdir(parents=True)
    (tmp_path / "b/internal/search/stories-999.txt").write_text("from a longer index")
    second = {p.name: p.read_bytes() for p in search_index.write(tmp_path / "b", index)}
    assert first == second == {p.name: p.read_bytes() for p in (tmp_path / "b/internal/search").iterdir()}


@pytest.mark.parametrize("index", [{"days": [], "stories": [], "records": [], "editions": {}}])
def test_an_empty_index_finds_nothing(tmp_path, index):
    folder = publish(tmp_path / "site", index, {"rubric": _rubric(), "sources": {}})
    out = compare(folder, [["search_coverage", {"query": "water"}], ["search_coverage", {"query": "https://a.example/b"}],
                           ["search_records", {}], ["search_records", {"q": "water"}]])
    assert out["different"] == []


def test_a_repeated_word_is_looked_up_once():
    """Each lookup reads a list again, so 500 characters of one word would take several times the work."""
    script = 'require("./web/core.js"); const r = EditionCore.research;' \
        'console.log(JSON.stringify([r.recordPlan({q: "Court court ruling COURT"}), r.plan("Court court ruling COURT").words]))'
    done = subprocess.run([NODE, "-e", script], cwd=config.ROOT, capture_output=True, encoding="utf-8", check=True)
    assert json.loads(done.stdout) == [["court", "ruling"]] * 2
