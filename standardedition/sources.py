"""Load the source list (outlets and official sources, their lean and type)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

import yaml

LEANS = ("left", "center", "right", "unrated")
TYPES = ("wire", "national", "regional", "international", "primary")
FETCHERS = ("rss", "federal_register", "congress", "fixture")
# For official sources only. A record has legal or statistical standing (a law,
# a rule, a court ruling, a vote, official statistics) and adds to a story's
# score. A statement is an institution describing its own work (a press
# release); it is listed but never adds to the score.
ROLES = ("record", "statement")

# Lean from published ratings. Each rating service's label maps to a number;
# the average decides the bucket. Lets the source list cite several raters
# instead of one, and shows the inputs on the site.
RATING_SCALE = {"left": -2, "lean left": -1, "center": 0, "lean right": 1, "right": 2}


def lean_from_ratings(ratings: dict[str, str]) -> str:
    values = [RATING_SCALE[v.lower()] for v in ratings.values()]
    mean = sum(values) / len(values)
    if mean <= -0.5:
        return "left"
    if mean >= 0.5:
        return "right"
    return "center"


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    url: str
    lean: str
    type: str
    fetcher: str = "rss"          # how to read it: rss, federal_register, congress
    topic: str | None = None      # default topic for items from this source
    max_items: int | None = None  # cap per edition (official sources can be very busy)
    role: str | None = None       # official sources only: record or statement
    ratings: dict = field(default_factory=dict, hash=False, compare=False)  # rater -> label
    # rater -> {"url", "checked"}: the rating page, and the day a person read it there.
    rating_sources: dict = field(default_factory=dict, hash=False, compare=False)
    # {"name", "url", "checked"}: who owns the outlet, and where that was read.
    # Shown to readers and nothing else: it never reaches the lean, weight or score.
    owner: dict | None = field(default=None, hash=False, compare=False)
    weight: float = 1.0           # coverage weight; balances sides with more outlets on the list
    params: dict = field(default_factory=dict, hash=False, compare=False)

    def record(self) -> dict:
        """What's published about a source, on the page and in edition files."""
        return {"name": self.name, "lean": self.lean, "type": self.type, "role": self.role,
                "weight": self.weight, "ratings": self.ratings, "rating_sources": self.rating_sources,
                "owner": self.owner}


def read_evidence(what: str, page: str, value: dict) -> dict:
    """The page a fact was read on and the day, both required."""
    url, checked = str(value.get("url") or ""), str(value.get("checked") or "")
    if not url.startswith("https://"):
        raise ValueError(f"{what} needs the https address of {page}")
    try:
        date.fromisoformat(checked)
    except ValueError:
        raise ValueError(f"{what} needs the date it was checked, as YYYY-MM-DD") from None
    return {"url": url, "checked": checked}


def read_owner(source_id: str, raw) -> dict | None:
    """An outlet's owner, with the page that says so and the day it was checked:

        owner: {name: Example Media, url: https://..., checked: 2026-12-14}

    docs/labeling.md says which level of owner to record. Two outlets share an
    owner when these names match exactly."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or not str(raw.get("name") or "").strip():
        raise ValueError(f"{source_id}: owner needs a name, a url and the date it was checked")
    return {"name": str(raw["name"]).strip(),
            **read_evidence(f"{source_id}: owner", "the page that names the owner", raw)}


def read_ratings(source_id: str, raw: dict) -> tuple[dict, dict]:
    """A source's ratings as (rater -> label, rater -> where it was read).
    A rating is a bare label, or a label with the page it came from and the day
    it was checked:

        ratings:
          AllSides: {label: lean left, url: https://..., checked: 2026-11-15}
    """
    labels, cited = {}, {}
    for rater, value in raw.items():
        label = value.get("label") if isinstance(value, dict) else value
        if str(label).lower() not in RATING_SCALE:
            raise ValueError(f"{source_id}: rating {rater}={label!r} must be one of {list(RATING_SCALE)}")
        labels[rater] = label
        if isinstance(value, dict):
            cited[rater] = read_evidence(f"{source_id}: rating {rater}", "its rating page", value)
    return labels, cited


def load_sources(path: Path) -> dict[str, Source]:
    data = yaml.safe_load(Path(path).read_text())
    out: dict[str, Source] = {}
    for raw in data.get("sources", []):
        ratings, rating_sources = read_ratings(raw["id"], raw.get("ratings") or {})
        src = Source(
            id=raw["id"],
            name=raw["name"],
            url=raw.get("url", ""),
            lean=lean_from_ratings(ratings) if ratings else raw.get("lean", "unrated"),
            type=raw.get("type", "national"),
            fetcher=raw.get("fetcher", "fixture" if raw.get("url") == "fixture" else "rss"),
            topic=raw.get("topic"),
            max_items=raw.get("max_items"),
            params=raw.get("params") or {},
            # Official sources must earn the record boost explicitly.
            role=(raw.get("role") or "statement") if raw.get("type") == "primary" else None,
            ratings=ratings,
            rating_sources=rating_sources,
            owner=read_owner(raw["id"], raw.get("owner")),
        )
        if src.lean not in LEANS:
            raise ValueError(f"{src.id}: unknown lean {src.lean!r} (use one of {LEANS})")
        if src.type not in TYPES:
            raise ValueError(f"{src.id}: unknown type {src.type!r} (use one of {TYPES})")
        if src.fetcher not in FETCHERS:
            raise ValueError(f"{src.id}: unknown fetcher {src.fetcher!r} (use one of {FETCHERS})")
        if src.owner and src.type == "primary":
            raise ValueError(f"{src.id}: owners are recorded for news outlets, not official sources")
        if src.role is not None and src.role not in ROLES:
            raise ValueError(f"{src.id}: unknown role {src.role!r} (use one of {ROLES})")
        if src.id in out:
            raise ValueError(f"duplicate source id {src.id!r}")
        out[src.id] = src
    return balance(out)


def balance(sources: dict[str, Source]) -> dict[str, Source]:
    """Weight rated outlets so each side counts equally toward coverage,
    however many outlets of that lean are on the list. With 4 left, 3 center
    and 3 right outlets, a left outlet counts 0.83 and the others 1.11."""
    rated = [s for s in sources.values() if s.type != "primary" and s.lean in ("left", "center", "right")]
    counts = {lean: sum(1 for s in rated if s.lean == lean) for lean in ("left", "center", "right")}
    per_side = len(rated) / 3 if rated else 0
    out = {}
    for sid, s in sources.items():
        if s in rated and counts[s.lean]:
            s = replace(s, weight=round(per_side / counts[s.lean], 4))
        out[sid] = s
    return out
