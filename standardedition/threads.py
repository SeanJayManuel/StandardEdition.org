"""Follow a developing story across days, and link stories within one day.

Each new story is matched to at most one story from the previous edition:
first by shared articles (the edition window overlaps, so a story still in
the news often keeps some of yesterday's articles), then by how similar their
headlines and article titles are. A match continues that story's thread, so
the page can say "Continuing story" instead of presenting it as new.

`related` finds stories in one edition that are about the same thing, so a story
page can point to them. Sharing a category isn't enough: most of a day's politics
stories have nothing to do with each other.
"""

from __future__ import annotations

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .db import Story, load_edition, previous_edition
from .sources import Source

# Provisional, from two days of real news. Every linked pair was about the same thing.
# It misses some: two stories on the war in Ukraine scored 0.12, as unrelated pairs do.
RELATED_SIMILARITY = 0.16
RELATED_LIMIT = 3


def _text(s: Story) -> str:
    return " ".join([s.headline, s.headline] + [a.title for a in s.articles])


def link(conn, edition_date: str, stories: list[Story], similarity: float = 0.25) -> int:
    """Set thread_id and day on each story. Returns how many continue a thread."""
    for i, s in enumerate(stories, 1):
        s.thread_id, s.day = f"{edition_date}-{i}", 1
    prev_date = previous_edition(conn, edition_date)
    if not prev_date or not stories:
        return 0
    prev = load_edition(conn, prev_date)
    if not prev:
        return 0

    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
    m = vec.fit_transform([_text(s) for s in stories] + [_text(p) for p in prev])
    sim = cosine_similarity(m[: len(stories)], m[len(stories):])

    pairs = []
    for i, s in enumerate(stories):
        urls = {a.url for a in s.articles}
        for j, p in enumerate(prev):
            shared = bool(urls & {a.url for a in p.articles})
            if shared or sim[i, j] >= similarity:
                pairs.append((1 if shared else 0, sim[i, j], i, j))
    used_new, used_prev, linked = set(), set(), 0
    for _, _, i, j in sorted(pairs, reverse=True):  # shared articles first, then most similar
        if i in used_new or j in used_prev:
            continue
        p = prev[j]
        stories[i].thread_id = p.thread_id or f"{prev_date}-{p.id}"
        stories[i].day = (p.day or 1) + 1
        used_new.add(i)
        used_prev.add(j)
        linked += 1
    return linked


def related(stories: list[Story], sources: dict[str, Source]) -> dict[int, list[int]]:
    """Each story's related stories in the same edition, as {story id: [ids, closest first]}.

    Two stories told only by official sources are never linked. Their wording is
    legal boilerplate ("interim final rule"), which scores up to 0.27 whatever the rule is about."""
    out: dict[int, list[int]] = {s.id: [] for s in stories}
    if len(stories) < 2:
        return out
    official = [all(a.source_id in sources and sources[a.source_id].type == "primary" for a in s.articles)
                for s in stories]
    vec = TfidfVectorizer(stop_words="english", sublinear_tf=True)
    m = vec.fit_transform([" ".join([_text(s), *s.bullets]) for s in stories])
    sim = cosine_similarity(m)
    for i, s in enumerate(stories):
        close = [j for j in range(len(stories))
                 if j != i and sim[i, j] >= RELATED_SIMILARITY and not (official[i] and official[j])]
        close.sort(key=lambda j: (-round(float(sim[i, j]), 6), j))
        out[s.id] = [stories[j].id for j in close[:RELATED_LIMIT]]
    return out
