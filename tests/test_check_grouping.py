"""The grouping check, on the invented sample articles. No feed and no embedding model:
a stand-in gives each article a chosen vector."""

import importlib.util
import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from standardedition import config, rubric
from standardedition.cluster import WORDS, embedded
from standardedition.db import Article
from standardedition.ingest import FeedHealth, load_fixtures
from standardedition.pipeline import run
from standardedition.sources import load_sources

SPEC = importlib.util.spec_from_file_location("check_grouping", config.ROOT / "scripts" / "check_grouping.py")
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)

SOURCES = load_sources(config.FIXTURE_SOURCES_PATH)
ARTICLES = load_fixtures(config.FIXTURE_ARTICLES_PATH)
BY_LEAN = {lean: [s.id for s in SOURCES.values() if s.lean == lean and s.type != "primary"] for lean in rubric.SPECTRUM}


def article(n, source, title="Talks in Vilnius ended"):
    return Article(source, f"https://x.test/{n}", title, "Officials from Vilnius met.", "2026-11-04T12:00:00+00:00")


LEFT, CENTER, RIGHT = (BY_LEAN[lean][0] for lean in rubric.SPECTRUM)
FIVE = [article(0, LEFT), article(1, CENTER), article(2, RIGHT), article(3, LEFT), article(4, RIGHT)]


def labels(events):
    return check.Labels(events, FIVE)


def test_a_group_is_judged_by_the_event_its_articles_share():
    found = labels({"talks": {"same": [0, 1], "related": [2]}})
    assert found.judge([FIVE[3]]) == "right"
    assert found.judge([FIVE[0], FIVE[1]]) == "right"
    assert found.judge([FIVE[0], FIVE[1], FIVE[2]]) == "loose"
    assert found.judge([FIVE[0], FIVE[1], FIVE[4]]) == "partly"
    assert found.judge([FIVE[0], FIVE[4]]) == "wrong"
    assert found.strays([FIVE[0], FIVE[1], FIVE[4]]) == [FIVE[4]]


def test_a_split_event_is_lost_only_when_no_group_has_two_outlets():
    found = labels({"talks": {"same": [0, 1, 2]}})
    assert found.missed([FIVE[:3]], SOURCES) == ([], [])
    assert found.missed([FIVE[:2], [FIVE[2]]], SOURCES) == (["talks"], [])
    assert found.missed([[a] for a in FIVE], SOURCES) == (["talks"], ["talks"])


def test_one_outlet_repeating_itself_is_not_a_missed_match():
    assert labels({"talks": {"same": [0, 3]}}).missed([[a] for a in FIVE], SOURCES) == ([], [])


def test_labels_must_point_at_real_articles():
    with pytest.raises(ValueError, match="talks"):
        labels({"talks": {"same": [99]}})


def test_the_stories_counted_are_the_ones_the_pipeline_writes(tmp_path):
    class Inputs:
        sources = SOURCES

        def articles(self, since=None):
            return ARTICLES, []

        def markets(self):
            return [], []

    edition = run(Inputs(), None, tmp_path / "t.db", "2026-11-04")
    window = edition.collection_window
    articles = [a for a in ARTICLES if window["start"] <= a.published_at <= window["end"]]
    counted = check.written(check.groups_of(articles, WORDS, SOURCES), SOURCES)
    assert counted
    assert {frozenset(a.key for a in g) for _, g in counted} == {frozenset(a.key for a in s.articles) for s in edition.stories}


def test_score_compares_every_setting(tmp_path, monkeypatch, capsys):
    def same_for_all(texts):
        return np.ones((len(texts), 3))

    monkeypatch.setattr(check, "best_available", lambda: embedded(same_for_all, "stand-in"))
    frozen, events, out = tmp_path / "a.json", tmp_path / "l.json", tmp_path / "o.json"
    frozen.write_text(json.dumps([vars(a) for a in FIVE]))
    events.write_text(json.dumps({"articles": check.code(frozen), "events": {"talks": {"same": [0, 1, 2, 3, 4]}}}))
    assert check.main(["score", str(frozen), str(events), "--sources", str(config.FIXTURE_SOURCES_PATH), "--out", str(out)]) == 0
    rows = json.loads(out.read_text())
    assert len(rows) == len(check.EMBEDDING_SETTINGS) + len(check.WORD_SETTINGS)
    assert rows[0]["right"] == rows[0]["three_sided"] == 1 and rows[0]["split"] == 0
    assert "| embeddings | 0.6 |" in capsys.readouterr().out
    assert check.main(["sheet", str(frozen)]) == 0
    first, *listed = capsys.readouterr().out.splitlines()
    assert first == f"articles {check.code(frozen)}" and len(listed) == len(FIVE)


def test_labels_for_other_articles_are_refused(tmp_path):
    """The docs reuse one path for each day, and old numbers would point at the new day's articles."""
    frozen, events = tmp_path / "a.json", tmp_path / "l.json"
    frozen.write_text(json.dumps([vars(a) for a in FIVE]))
    events.write_text(json.dumps({"articles": check.code(frozen), "events": {"talks": {"same": [0, 1]}}}))
    frozen.write_text(json.dumps([vars(a) for a in reversed(FIVE)]))
    with pytest.raises(SystemExit, match="isn't labels for"):
        check.main(["score", str(frozen), str(events), "--sources", str(config.FIXTURE_SOURCES_PATH)])


def test_score_stops_if_the_model_didnt_load(monkeypatch):
    monkeypatch.setattr(check, "best_available", lambda: WORDS)
    with pytest.raises(SystemExit, match="didn't load"):
        check.settings(FIVE)


def test_fetch_freezes_only_the_window(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)
    fresh, stale = article(0, LEFT), article(1, RIGHT)
    fresh.published_at = (now - timedelta(hours=1)).isoformat()
    stale.published_at = (now - timedelta(hours=config.LOOKBACK_HOURS + 1)).isoformat()
    monkeypatch.setattr(check, "fetch_all", lambda sources, since: ([fresh, stale, fresh], [FeedHealth(LEFT, False, 0, "down")]))
    path = tmp_path / "new" / "a.json"
    assert check.main(["fetch", str(path), "--sources", str(config.FIXTURE_SOURCES_PATH)]) == 0
    assert check.load_articles(path) == [fresh]
