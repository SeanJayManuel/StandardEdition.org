"""The day's big subjects: names that many of its stories are about.
docs/ranking.md is the plain-language version, and any change here must update it.

When one event fills the news, grouping leaves dozens of stories about it, each on a
different part. They're separate stories, but a front page made of them tells a reader
one thing five times. So each story carries the big subjects it's about, and the front
page gives each subject one place (`frontPage` in web/core.js). Nothing is dropped and no
score changes.

A subject is a name and nothing else, so "more stories on Cuba" is true by definition. Text
similarity was tried first. It put a temple shooting with a bus crash.
"""

from __future__ import annotations

import re
from collections import Counter

from .cluster import WORD, bare, proper_names
from .db import Story

# A name in this many of the day's stories is a big subject. Provisional, from nine editions.
MIN_STORIES = 4

# Names that run through unrelated stories, so sharing one says nothing about the subject:
# the president, public bodies, parties, US states, dates and holidays. Westmark is the
# invented state in the sample edition.
TOO_GENERAL = frozenset("""
    trump president vice white house senate congress supreme court department justice secretary minister prime
    state states united federal national international government administration act union news washington
    america american americans democrat democrats democratic republican republicans gop
    north south east west northern southern eastern western
    alabama alaska arizona arkansas california colorado connecticut delaware florida georgia hawaii idaho illinois
    indiana iowa kansas kentucky louisiana maine maryland massachusetts michigan minnesota mississippi missouri
    montana nebraska nevada ohio oklahoma oregon pennsylvania tennessee texas utah vermont virginia wisconsin wyoming westmark
    january february march april may june july august september october november december
    monday tuesday wednesday thursday friday saturday sunday
    christmas eve year day easter thanksgiving hanukkah ramadan
""".split())
# States and cities of two words, whose parts mean something else alone ("Mexico").
_TWO_WORDS = re.compile(r"\b(?:New (?:York|Jersey|Mexico|Hampshire|Orleans|Year)|(?:North|South) (?:Carolina|Dakota)|"
                        r"West Virginia|Rhode Island|Los Angeles|San (?:Francisco|Diego|Antonio))\b")

# People and things of a place count as that place.
_PLACE = {
    "american": "america", "british": "britain", "canadian": "canada", "chinese": "china", "cuban": "cuba",
    "egyptian": "egypt", "european": "europe", "french": "france", "german": "germany", "indian": "india",
    "iranian": "iran", "iraqi": "iraq", "israeli": "israel", "japanese": "japan", "korean": "korea",
    "lebanese": "lebanon", "mexican": "mexico", "nigerian": "nigeria", "pakistani": "pakistan", "russian": "russia",
    "sudanese": "sudan", "syrian": "syria", "taiwanese": "taiwan", "turkish": "turkey", "ukrainian": "ukraine",
    "venezuelan": "venezuela",
}
_RUN = re.compile(r"[A-Z][\w'’\-]+(?: [A-Z][\w'’\-]+)*")


def _name(word: str) -> str:
    word = bare(word).lower()
    return _PLACE.get(word, _PLACE.get(word.removesuffix("s"), word))


def _words(text: str) -> set[str]:
    return {_name(w) for w in WORD.findall(_TWO_WORDS.sub(" ", text)) if w[0].isupper()}


def _sentences(s: Story) -> list[str]:
    return [part for b in s.bullets for part in re.split(r"(?<=[.!?])\s+", b)]


def _about(s: Story, names: set[str]) -> set[str]:
    """Names in the story's headline, or in most of its reports' headlines."""
    titles = [_words(a.title) for a in s.articles]
    used = Counter(n for t in titles for n in t)
    return names & (_words(s.headline) | {n for n, count in used.items() if count * 2 > len(titles)})


def names_subject(title: str, subject: str) -> bool:
    """Whether a headline names a big subject, as `subjects` shows it."""
    return {_name(w) for w in WORD.findall(subject)} <= _words(title)


def _shown(name: str, sentences: list[str]) -> str:
    """The name as our stories usually write it, so "kong" reads "Hong Kong". A longer
    form used only sometimes ("Cuba Policy Office") isn't the name."""
    runs = Counter(run for text in sentences for match in _RUN.findall(text)
                   if name in (run := re.sub(r"['’]s\b", "", match)).lower().split())
    best, used = runs.most_common(1)[0] if runs else ("", 0)
    return best if used * 2 > runs.total() else name.capitalize()


def _learn(stories: list[Story]) -> tuple[list[str], dict[int, set[str]], Counter]:
    """Our sentences, the names each story is about, and how many stories are about each name."""
    # Learned from our own sentences, which every edition file keeps. Outlets' summaries aren't kept.
    sentences = [text for s in stories for text in _sentences(s)]
    names = {_name(w) for w in proper_names(_TWO_WORDS.sub(" ", text) for text in sentences)} - TOO_GENERAL
    about = {s.id: _about(s, names) for s in stories}
    return sentences, about, Counter(n for found in about.values() for n in found)


def own_names(stories: list[Story]) -> dict[int, set[str]]:
    """The names each story is about that aren't a big subject, so sharing one is a hint."""
    _, about, count = _learn(stories)
    return {sid: {n for n in found if count[n] < MIN_STORIES} for sid, found in about.items()}


def shared_names(title: str, names: set[str]) -> set[str]:
    return names & _words(title)


def subjects(stories: list[Story]) -> dict[int, list[str]]:
    """Each story's big subjects, as {story id: [names, the day's biggest first]}."""
    sentences, about, count = _learn(stories)
    big = sorted((n for n in count if count[n] >= MIN_STORIES), key=lambda n: (-count[n], n))
    shown = {n: _shown(n, sentences) for n in big}
    return {sid: list(dict.fromkeys(shown[n] for n in big if n in found)) for sid, found in about.items()}
