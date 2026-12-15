"""Paths and settings. Everything can be overridden with environment variables."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Settings were named BN_... before the rename. Stop, so an old name isn't silently ignored.
_old = sorted(k for k in os.environ if k.startswith("BN_"))
if _old:
    raise SystemExit(f"Settings now start with SE_, not BN_. Rename: {', '.join(_old)}.")

DB_PATH = Path(os.environ.get("SE_DB", ROOT / "data" / "standardedition.db"))
# Outlets' feed summaries from the last run, for the next one. Never commit or publish it.
FEED_TEXT_PATH = ROOT / "data" / "feed-text.json"
ARCHIVE_DIR = Path(os.environ.get("SE_ARCHIVE", ROOT / "archive"))
CORRECTIONS_PATH = ROOT / "corrections.yaml"
LEDGER_PATH = ROOT / "LEDGER.md"
MARKETS_PATH = ROOT / "markets.yaml"
FIXTURE_MARKETS_PATH = ROOT / "fixtures" / "markets.json"
SOURCES_PATH = Path(os.environ.get("SE_SOURCES", ROOT / "sources.yaml"))
FIXTURE_SOURCES_PATH = ROOT / "fixtures" / "sources.yaml"
FIXTURE_ARTICLES_PATH = ROOT / "fixtures" / "articles.json"
FIXTURE_REWRITES_PATH = ROOT / "fixtures" / "rewrites.json"
STYLE_GUIDE_PATH = ROOT / "editorial" / "style_guide.md"
BANNED_WORDS_PATH = ROOT / "editorial" / "banned_words.txt"


def sources_path(sample: bool) -> Path:
    return FIXTURE_SOURCES_PATH if sample else SOURCES_PATH


# Public base URL, used for links inside RSS feeds.
BASE_URL = os.environ.get("SE_BASE_URL", "http://localhost:8000").rstrip("/")

# Where the code lives (linked from the page).
REPO_URL = os.environ.get("SE_REPO_URL", "https://github.com/SeanJayManuel/StandardEdition.org")

# Whether the site keeps an offline copy of the last edition (web/sw.js). False
# publishes web/sw-withdraw.js instead, which removes it from readers' browsers.
OFFLINE_COPY = True

# A private way to reach us, shown on the About page. Empty until the mailbox works.
CONTACT_EMAIL = os.environ.get("SE_CONTACT_EMAIL", "")

# Model used to write neutral summaries. A small model is enough for this job.
MODEL = os.environ.get("SE_MODEL", "claude-haiku-5-5")

# How far back an edition looks for articles, and how close in time two
# articles must be to be considered the same story.
LOOKBACK_HOURS = int(os.environ.get("SE_LOOKBACK_HOURS", "36"))
CLUSTER_WINDOW_HOURS = int(os.environ.get("SE_CLUSTER_WINDOW_HOURS", "48"))
# Two scales, so two settings. Both come from one day of real news: provisional (roadmap L6).
EMBEDDING_SIMILARITY = float(os.environ.get("SE_EMBEDDING_SIMILARITY", "0.60"))
WORD_SIMILARITY = float(os.environ.get("SE_WORD_SIMILARITY", "0.14"))
MODEL_CACHE = ROOT / "data" / "models"

# Two stories on consecutive days are the same developing story when their
# headlines and article titles are this similar, or when they share an article.
THREAD_SIMILARITY = float(os.environ.get("SE_THREAD_SIMILARITY", "0.25"))
