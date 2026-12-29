"""Turn a cluster of articles into one calm story.

The writers, chosen in pipeline.pick_writer:
  1. local (needs SE_WRITER_URL and SE_WRITER_MODEL): any OpenAI-compatible
     server, such as Ollama or llama.cpp, so a fork needs no paid key
  2. Claude (needs ANTHROPIC_API_KEY)
  3. mock: canned example output from fixtures/rewrites.json (demo only)
  4. fallback: no model. Picks the most neutral source headline and the
     first sentences of source summaries that pass the banned-word linter.

Local and Claude both follow editorial/style_guide.md.

Every result goes through the linter. A model draft that fails is retried once
with the offending lines quoted. If it still fails, only those lines are removed,
and a headline that fails is written again. The fallback is used when no bullet
is left, or no reply could be read. `Draft.checks` says why either way.

Then every draft is fact-checked against its sources (`check_facts`):
  - numbers: every number in a bullet, the headline or "what's next" must appear
    in the sources
  - model (with a writer that `checks_facts`): a second call confirms each of
    them is supported
Unsupported bullets and "what's next" lines are dropped. An unsupported headline
is written again once and checked again (`replace_headline`); if that fails too,
the story runs under an outlet's title. All of it is logged in `Draft.checks`,
which is published with the edition.
"""

from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass, field, replace
from pathlib import Path

from .db import Article
from .reposts import reposts
from .sources import Source
from .topics import TOPIC_DESCRIPTIONS, guess_region, guess_topic, normalize

QUOTE_RE = re.compile(r"\"[^\"]*\"|“[^”]*”")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
TYPE_PRIORITY = {"wire": 0, "primary": 1, "national": 2, "international": 3, "regional": 4}
LEAN_PRIORITY = {"center": 0, "unrated": 1, "left": 2, "right": 2}
SPECTRUM = ("left", "center", "right")
BANNED_REASON = "words the style guide bans: "


@dataclass
class Draft:
    headline: str
    bullets: list[str]
    whats_next: str | None
    topic: str
    region: str
    written_by: str
    checks: dict = field(default_factory=dict)
    sides: dict = field(default_factory=dict)  # what each side's outlets reported


# ---------------------------------------------------------------- linter

def load_banned(path: Path) -> list[str]:
    words = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            words.append(line.lower())
    return words


# "An act of war on Monday" isn't the "war on" the list means.
ACT_OF_WAR_RE = re.compile(r"\bacts? of war\b", re.I)


def lint(text: str, banned: list[str]) -> list[str]:
    """Return banned terms found outside quotation marks."""
    unquoted = ACT_OF_WAR_RE.sub(" ", QUOTE_RE.sub(" ", text)).lower()
    found = []
    for term in banned:
        if re.search(rf"(?<![\w-]){re.escape(term)}(?![\w-])", unquoted):
            found.append(term)
    return found


OUTLET_ALIASES = {
    "Al Jazeera English": "Al Jazeera", "BBC News": "BBC", "CBS News": "CBS",
    "Fox News": "Fox", "United Press International": "UPI", "DW": "Deutsche Welle",
}


def outlet_credits(sources: dict[str, Source]) -> re.Pattern:
    """Match publication credits, leaving speakers and outlets in the news alone."""
    names = set()
    for source in sources.values():
        if source.type == "primary":
            continue
        name = source.name.split(" (")[0]
        if name != "The Hill":  # without "The" it is a surname, or Congress
            name = name.removeprefix("The ")
        names.add(name)
        if name in OUTLET_ALIASES:
            names.add(OUTLET_ALIASES[name])
    outlets = "|".join(re.escape(name) for name in sorted(names)) or r"(?!)"
    # Names keep their capitals, so "the reason found" isn't a credit to Reason.
    credit = rf"(?:[Tt]he\s+)?(?:{outlets})\b"
    return re.compile(
        rf"\b(?i:according to|(?:reported|cited|identified) by|told|in an? (?:report|interview) (?:from|with|by))\s+{credit}"
        rf"|\b{credit}\s+(?:reports?|reported|says|said|writes|wrote|found|confirmed|linked|cited|citing|attributed)\b")


# ---------------------------------------------------------------- prompt

OUTPUT_CONTRACT = """
Return ONLY a JSON object, no prose, with these keys:
  "headline":   string, under 12 words
  "bullets":    up to 5 full sentences (aim for 3 to 5), one fact each, that read in order as a short account
  "whats_next": string or null (a scheduled vote, ruling, deadline or effective date only)
  "sides":      object with the keys "left", "center" and "right", each an array of 1 or 2 full sentences
                written only from that side's articles. Leave out a side with no articles. Use {} if
                fewer than two sides have articles.
  "topic":      the one category that fits best:
""" + "".join(f"                {k}: {v}\n" for k, v in TOPIC_DESCRIPTIONS.items())


def list_articles(articles: list[Article], sources: dict[str, Source]) -> str:
    parts = ["Here are news articles about the same event, from outlets across the political spectrum.\n"]
    copies = reposts(articles)

    def name(a: Article) -> str:
        src = sources.get(a.source_id)
        return src.name if src else a.source_id

    for i, a in enumerate(articles, 1):
        src = sources.get(a.source_id)
        lean = f", {src.lean}" if src and src.type != "primary" else ""
        same = f" (repeats the {name(copies[a.url])} report)" if a.url in copies else ""
        parts.append(f"[{i}] {name(a)}{lean}{same}\nTitle: {a.title}\nSummary: {a.summary}\n")
    return "\n".join(parts)


def build_prompt(articles: list[Article], sources: dict[str, Source]) -> str:
    return list_articles(articles, sources) + (
        "\nWrite one Standard Edition story from these articles, following the style guide exactly. "
        "Use only facts found in the articles. Do not copy the outlets' wording or cite outlets in the bullets."
    )


def _parse(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("no JSON object in model output")
    data = json.loads(text[start : end + 1])
    bullets = [str(b).strip() for b in data.get("bullets", []) if str(b).strip()]
    if not data.get("headline") or not bullets:
        raise ValueError("model output missing headline or bullets")
    return {
        "headline": str(data["headline"]).strip(),
        "bullets": bullets[:5],
        "sides": data.get("sides"),
        "whats_next": (str(data["whats_next"]).strip() or None) if data.get("whats_next") else None,
        "topic": normalize(data.get("topic")),
        "region": None,
    }


# ---------------------------------------------------------------- writers
#
# A writer only turns a prompt into text. It has a `model` name, says whether
# it `checks_facts` (a second read of the finished story), and has `complete`. The
# rules for using that text, like parsing, retries and linting, are in
# draft_from_writer and apply to every writer.
#
# `complete` raises FailedReply when the model stopped early, so partial text
# is never parsed. Writers that make real calls keep token totals in `usage`,
# which stays None until a call reports them. Every call counts, failed ones too.

MAX_TOKENS = 2000  # Other writers: room for the reply. Running out means a failed reply.
CLAUDE_MAX_TOKENS = 8000  # Includes adaptive thinking and the structured reply.
LOCAL_TIMEOUT = 300  # Seconds. Local models can be slow.


class FailedReply(RuntimeError):
    """The model stopped before finishing. `retry` says if asking again could help."""

    def __init__(self, reason: str, retry: bool = True):
        super().__init__(reason)
        self.retry = retry


def _tally(usage: dict | None, input_tokens: int, output_tokens: int) -> dict:
    usage = usage or {"input_tokens": 0, "output_tokens": 0}
    return {"input_tokens": usage["input_tokens"] + input_tokens,
            "output_tokens": usage["output_tokens"] + output_tokens}


class ClaudeWriter:
    checks_facts = True
    usage = None

    def __init__(self, model: str, client=None):
        if client is None:
            import anthropic  # imported here so the package works without the SDK configured

            client = anthropic.Anthropic()
        self.client = client
        self.model = model

    def complete(self, system: str, messages: list[dict], max_tokens: int = CLAUDE_MAX_TOKENS) -> str:
        resp = self.client.messages.create(
            model=self.model, max_tokens=max_tokens, system=system, messages=messages,
            output_config={"effort": "low"},
        )
        self.usage = _tally(self.usage, resp.usage.input_tokens, resp.usage.output_tokens)
        if resp.stop_reason == "refusal":
            raise FailedReply("refusal", retry=False)
        if resp.stop_reason == "max_tokens":
            raise FailedReply("max_tokens")
        return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")


class LocalWriter:
    """Any server with an OpenAI-compatible chat endpoint, such as Ollama or llama.cpp."""

    checks_facts = True
    usage = None

    def __init__(self, url: str, model: str, opener=urllib.request.urlopen):
        self.url = url.rstrip("/") + "/v1/chat/completions"
        self.model = model
        self.opener = opener

    def complete(self, system: str, messages: list[dict], max_tokens: int = MAX_TOKENS) -> str:
        body = {"model": self.model, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, *messages]}
        request = urllib.request.Request(self.url, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        with self.opener(request, timeout=LOCAL_TIMEOUT) as resp:
            data = json.load(resp)
        if data.get("usage"):  # not every server reports it, and a missing count isn't zero
            self.usage = _tally(self.usage, data["usage"].get("prompt_tokens", 0),
                                data["usage"].get("completion_tokens", 0))
        choice = data["choices"][0]
        if choice.get("finish_reason") == "content_filter":
            raise FailedReply("content_filter", retry=False)
        if choice.get("finish_reason") == "length":
            raise FailedReply("length")
        return choice["message"]["content"] or ""


class MockWriter:
    """Demo writer: returns the canned output for the first article it recognizes."""

    model = "mock"
    checks_facts = False
    usage = None

    def __init__(self, rewrites_path: Path, articles_path: Path):
        titles = {a["url"]: a["title"] for a in json.loads(Path(articles_path).read_text())["articles"]}
        rewrites = json.loads(Path(rewrites_path).read_text())["rewrites"]
        self.by_title = {titles[r["match_url"]]: r for r in rewrites}

    def complete(self, system: str, messages: list[dict], max_tokens: int = MAX_TOKENS) -> str:
        titles = TITLE_RE.findall(messages[0]["content"])
        return next((json.dumps(self.by_title[t]) for t in titles if t in self.by_title), "")


TITLE_RE = re.compile(r"^Title: (.*)$", re.M)


class NoUsableDraft(RuntimeError):
    """The model answered, but nothing it wrote can run. `dropped` lists the lines that broke the style guide."""

    def __init__(self, reason: str, dropped: list[dict]):
        super().__init__(reason)
        self.dropped = dropped


def style_problems(line: str, banned: list[str], credits: re.Pattern | None = None) -> str:
    """Why a line breaks the style guide, or "". Outlet credits only count when `credits` is given."""
    found = []
    words = lint(line, banned)
    if words:
        found.append(BANNED_REASON + ", ".join(words))
    if credits and credits.search(line):
        found.append("credits a news outlet")
    return "; ".join(found)


def remove_style_breaks(draft: Draft, banned: list[str], credits: re.Pattern) -> tuple[Draft, list[dict]]:
    """The draft without the lines that break the style guide, and those lines with their reasons.
    A headline is only listed, because a story needs one: write_story replaces it."""
    dropped = []

    def passes(line: str, label: str = "", credits: re.Pattern | None = None) -> bool:
        problem = style_problems(line, banned, credits)
        if problem:
            dropped.append({"text": line, "reason": _named(label, problem)})
        return not problem

    passes(draft.headline, HEADLINE.lower())
    bullets = [b for b in draft.bullets if passes(b, credits=credits)]
    whats_next = draft.whats_next if draft.whats_next and passes(draft.whats_next, WHATS_NEXT.lower()) else None
    sides = {lean: [line for line in lines if passes(line, lean)] for lean, lines in draft.sides.items()}
    return replace(draft, bullets=bullets, whats_next=whats_next, sides=sides), dropped


def draft_from_writer(writer, style_guide: str, articles: list[Article], sources: dict[str, Source],
                      banned: list[str]) -> tuple[Draft, list[dict]]:
    """Ask for a story, and once more if the reply is unusable or breaks the style guide.
    If the second try is no better, keep the lines that pass. Returns the draft and the lines
    removed from it, and raises NoUsableDraft when no bullet is left."""
    system = style_guide + "\n\n" + OUTPUT_CONTRACT
    messages = [{"role": "user", "content": build_prompt(articles, sources)}]
    credits = outlet_credits(sources)
    usable, tries, broken = None, [], []
    for _attempt in range(2):
        try:
            text = writer.complete(system, messages)
        except FailedReply as exc:
            print(f"  failed reply from {writer.model}: {exc}")
            tries.append(f"failed reply ({exc})")
            if not exc.retry:
                break
            continue
        try:
            data = _parse(text)
        except (ValueError, json.JSONDecodeError) as exc:
            print(f"  unreadable reply from {writer.model}: {exc}")
            tries.append("unreadable reply")
            messages += [
                {"role": "assistant", "content": text},
                {"role": "user", "content": "That was not valid JSON with the required keys. Return only the JSON object."},
            ]
            continue
        draft, dropped = remove_style_breaks(_to_draft(data, articles, sources, writer.model), banned, credits)
        if not dropped:
            return draft, []
        for d in dropped:
            print(f"  breaks the style guide: {d['reason']}: {d['text']}")
        tries.append("broke the style guide")
        broken += dropped
        if draft.bullets:
            usable = draft, dropped
        messages += [
            {"role": "assistant", "content": text},
            {"role": "user", "content": "These lines break the style guide:\n"
                + "\n".join(f"- {d['text']}\n  Problem: {d['reason']}" for d in dropped)
                + "\nRewrite these lines and keep the rest. Say it in plain words instead of the banned ones, which are allowed only "
                  "inside a short, attributed quote in double quotation marks. Where a bullet credits a news outlet, "
                  "attribute the detail to the original speaker or document, qualify it as a single report, or omit "
                  "it. If the outlet is itself the news, state what it did. Return only the JSON object, "
                  "with the whole story."},
        ]
    if usable:
        return usable
    raise NoUsableDraft("no usable draft: " + ", then ".join(tries), broken)


def _verify_with_model(writer, statements, articles, sources) -> dict[int, dict]:
    listing = "\n".join(f"{i}. {s}" for i, s in enumerate(statements, 1))
    content = list_articles(articles, sources) + "\n\nStatements:\n" + listing
    text = writer.complete(VERIFY_PROMPT, [{"role": "user", "content": content}])
    start, end = text.find("["), text.rfind("]")
    items = json.loads(text[start : end + 1])
    if not isinstance(items, list) or len(items) != len(statements):
        raise ValueError("verification must include every statement exactly once")
    verdicts = {}
    for item in items:
        if (not isinstance(item, dict) or type(item.get("n")) is not int
                or not 1 <= item["n"] <= len(statements) or item["n"] in verdicts
                or type(item.get("supported")) is not bool):
            raise ValueError("invalid verification verdict")
        # Citation text must occur verbatim in a supplied source. A model's
        # support assessment remains a model judgment, not a proof of truth.
        evidence = []
        for cite in item.get("sources", []) if isinstance(item.get("sources", []), list) else []:
            if not isinstance(cite, dict) or type(cite.get("article")) is not int:
                continue
            index, quote = cite["article"], cite.get("quote")
            if not 1 <= index <= len(articles) or not isinstance(quote, str) or not quote.strip():
                continue
            a = articles[index - 1]
            if quote in a.title or quote in a.summary:
                evidence.append({"source_id": a.source_id, "url": a.url, "quote": quote})
        item["evidence"] = evidence if item["supported"] else []
        verdicts[item["n"]] = item
    return verdicts


def first_sentence(text: str) -> str:
    """Keep titles and initials attached to the sentence they introduce."""
    text = text.strip()
    titles = {"sen.", "rep.", "dr.", "mr.", "mrs.", "ms.", "gov.", "rev.",
              "gen.", "lt.", "col.", "prof.", "st."}
    for boundary in SENTENCE_RE.finditer(text):
        prefix = text[:boundary.start()]
        last = prefix.split()[-1].lower()
        following = text[boundary.end():]
        if last in titles:
            continue
        if re.fullmatch(r"(?:[a-z]\.)+", last) and (
            len(last) == 2 or following[:1].islower()
        ):
            continue
        return prefix
    return text


def by_neutrality(articles: list[Article], sources: dict[str, Source]) -> list[Article]:
    """Wire and center outlets first."""
    def rank(a: Article):
        s = sources.get(a.source_id)
        return (
            TYPE_PRIORITY.get(s.type, 9) if s else 9,
            LEAN_PRIORITY.get(s.lean, 9) if s else 9,
            len(a.title),
        )

    return sorted(articles, key=rank)


def plainest_title(articles: list[Article], sources: dict[str, Source], banned: list[str]) -> Article:
    """The article whose title can stand as the headline when no written one can."""
    ordered = by_neutrality(articles, sources)
    return next((a for a in ordered if not lint(a.title, banned)), ordered[0])


def fallback(articles: list[Article], sources: dict[str, Source], banned: list[str]) -> Draft:
    ordered = by_neutrality(articles, sources)
    headline = plainest_title(articles, sources, banned).title

    bullets, seen = [], set()
    credits = outlet_credits(sources)
    for a in ordered:
        first = first_sentence(a.summary) if a.summary else ""
        key = first.lower()[:60]
        if first and key not in seen and not lint(first, banned) and not credits.search(first):
            bullets.append(first)
            seen.add(key)
        if len(bullets) == 3:
            break
    if not bullets:
        bullets = ["See the linked sources for details."]
    return _to_draft(
        {"headline": headline, "bullets": bullets, "whats_next": None, "topic": None, "region": None},
        articles, sources, "fallback",
    )


def _to_draft(data: dict, articles: list[Article], sources: dict[str, Source], written_by: str) -> Draft:
    text = " ".join([a.title + " " + a.summary for a in articles])
    srcs = [sources[a.source_id] for a in articles if a.source_id in sources]
    types = {s.type for s in srcs}
    hints = {s.topic for s in srcs if s.topic}
    hint = next(iter(hints)) if len(hints) == 1 and all(s.topic for s in srcs) else None
    return Draft(
        headline=data["headline"],
        bullets=list(data["bullets"]),
        whats_next=data.get("whats_next"),
        topic=normalize(data.get("topic")) or normalize(hint) or guess_topic(text),
        region=data.get("region") or guess_region(text, types),
        written_by=written_by,
        sides=_clean_sides(data.get("sides"), srcs),
    )


def _clean_sides(sides, srcs: list[Source]) -> dict:
    """Keep only sides that have articles, at two sentences each."""
    if not isinstance(sides, dict):
        return {}
    covered = {s.lean for s in srcs if s.type != "primary"} & set(SPECTRUM)
    return {lean: [str(x).strip() for x in lines if str(x).strip()][:2]
            for lean, lines in sides.items() if lean in covered and isinstance(lines, list)}


# ---------------------------------------------------------------- fact check

NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}


def numbers(text: str) -> set[str]:
    """Numbers in a text, normalized: '14,200' -> '14200', '03' -> '3'.
    Month names count as their number, so 'November 3' matches '2026-11-03'."""
    out = set()
    for n in NUM_RE.findall(text):
        n = n.replace(",", "").rstrip(".")
        whole, _, frac = n.partition(".")
        out.add((whole.lstrip("0") or "0") + ("." + frac if frac else ""))
    for name, i in MONTHS.items():  # capitalized whole words only, so the verb "may" isn't May
        if re.search(rf"\b{name.capitalize()}\b", text):
            out.add(str(i))
    return out


def unsupported_numbers(text: str, source_text: str) -> set[str]:
    return numbers(text) - numbers(source_text)


VERIFY_PROMPT = """Below are news articles and a list of numbered statements written from them.
For each statement, decide if the articles support it. A statement is supported only if
every fact in it appears in at least one article; attributed claims ("X said") are
supported if the article reports that X said it.

A statement that starts with "What's next:" names a coming event. Judge the sentence after
the label.

A statement that starts with "Headline:" is the story's headline. Headlines compress, so
judge what a reader would take from it, not what it leaves out. Missing details, names or
attribution, a general word for a specific one, and the present tense for a past event are
all fine. A headline is unsupported only if it tells the reader something the articles don't
say: the wrong role for a person, the wrong person or group acting, the wrong status (a plan
or proposal as done, a future or former office as current), or a stronger claim than the
articles make. A title says the person held that office when the news happened, even if it's
only there to name them. If they hadn't started yet or had already left, the headline is
unsupported, however small the slip looks. Someone whose leaving is the news keeps the title.
To judge a headline, first write down as its reason who the articles say acted, what office
they held at the time, what they did, and whether it has happened yet. Then compare.

Return ONLY a JSON array, one object per statement: {"n": <number>, "reason": "<short>", "supported": true|false, "sources": [{"article": <article number>, "quote": "<verbatim supporting excerpt>"}]}.
For supported statements, cite the article numbers above and exact excerpts supporting the statement.
Do not invent excerpts. Use an empty sources array when unsupported.
"""


def _check_sides(draft: Draft, articles: list[Article], sources: dict[str, Source], writer, dropped: list[dict]) -> dict:
    """Each side's sentences are checked only against that side's own articles.
    One side alone adds nothing to the story's summary, so it isn't kept."""
    kept = {}
    for lean, lines in draft.sides.items():
        theirs = [a for a in articles if a.source_id in sources and sources[a.source_id].lean == lean]
        text = " ".join(a.title + " " + a.summary for a in theirs)
        good = []
        for line in lines:
            bad = unsupported_numbers(line, text)
            if bad:
                dropped.append({"text": line, "reason": f"{lean}: numbers not in that side's sources: " + ", ".join(sorted(bad))})
            else:
                good.append(line)
        if writer is not None and writer.checks_facts and good:
            try:
                verdicts = _verify_with_model(writer, good, theirs, sources)
            except Exception as exc:  # unchecked side sentences aren't published
                dropped += [{"text": line, "reason": f"{lean}: model check failed ({exc.__class__.__name__})"} for line in good]
                good = []
            else:
                for i, line in enumerate(list(good), 1):
                    v = verdicts[i]
                    if not v["supported"]:
                        good.remove(line)
                        dropped.append({"text": line, "reason": f"{lean}: model: " + str(v.get("reason", "not supported"))})
        if good:
            kept[lean] = good
    return kept if len(kept) > 1 else {}


# What a statement is called in its reason and in the model check. Bullets need no name.
WHATS_NEXT, HEADLINE = "What's next", "Headline"


def _named(kind: str, text: str) -> str:
    return f"{kind}: {text}" if kind else text


def _is_headline(dropped: dict, headline: str) -> bool:
    return dropped["text"] == headline and dropped["reason"].startswith(HEADLINE.lower())


def check_facts(draft: Draft, articles: list[Article], sources: dict[str, Source], writer=None,
                broke_style: list[dict] | None = None) -> Draft:
    """`broke_style` lists lines already removed for breaking the style guide, so the log has them all."""
    source_text = " ".join(a.title + " " + a.summary for a in articles)
    dropped = list(broke_style or [])

    def drop(kind: str, text: str, reason: str) -> None:
        dropped.append({"text": text, "reason": _named(kind.lower(), reason)})

    stated = [("", b) for b in draft.bullets]
    if draft.whats_next:
        stated.append((WHATS_NEXT, draft.whats_next))
    if not any(_is_headline(d, draft.headline) for d in dropped):  # one that broke the style guide is out already
        stated.append((HEADLINE, draft.headline))
    kept = []
    for kind, text in stated:
        bad = unsupported_numbers(text, source_text)
        if bad:
            drop(kind, text, "numbers not in sources: " + ", ".join(sorted(bad)))
        else:
            kept.append((kind, text))
    method = "numbers"
    claims = [(kind, {"text": text, "status": "numbers-only", "sources": []}) for kind, text in kept]

    # A story with no bullets left is thrown away, so there is nothing to ask about.
    if writer is not None and writer.checks_facts and any(not kind for kind, _ in kept):
        try:
            verdicts = _verify_with_model(writer, [_named(kind, text) for kind, text in kept], articles, sources)
        except Exception as exc:  # a failed check never blocks the edition; it is logged
            method = f"numbers (model check failed: {exc.__class__.__name__})"
            claims = [(kind, {**claim, "status": "unchecked"}) for kind, claim in claims]
        else:
            method = "numbers+model"
            claims = []
            for i, (kind, text) in enumerate(kept, 1):
                v = verdicts[i]
                if v["supported"]:
                    claims.append((kind, {"text": text, "status": "model-supported", "sources": v["evidence"]}))
                else:
                    drop(kind, text, "model: " + str(v.get("reason", "not supported")))

    draft.sides = _check_sides(draft, articles, sources, writer, dropped)
    draft.bullets = [claim["text"] for kind, claim in claims if not kind]
    draft.whats_next = next((claim["text"] for kind, claim in claims if kind == WHATS_NEXT), None)
    headline = next((claim for kind, claim in claims if kind == HEADLINE), None)
    side_lines = sum(len(lines) for lines in draft.sides.values())
    draft.checks = {"method": method, "checked": len(claims) + side_lines + len(dropped), "dropped": dropped,
                    # Whether the headline passed as first written. `headline` is about the one published.
                    "headline_ok": headline is not None,
                    "claims": [claim for kind, claim in claims if kind != HEADLINE]}
    if headline:
        draft.checks["headline"] = {"from": "draft", "status": headline["status"], "sources": headline["sources"]}
        if draft.written_by == "fallback":  # the no-model writer always uses an outlet's title
            article = next(a for a in articles if a.title == draft.headline)
            draft.checks["headline"] |= {"from": "outlet", "sources": [_title_source(article)]}
    return draft


def _title_source(article: Article) -> dict:
    """Whose title a story runs under. The reader names this outlet beside the summary."""
    return {"source_id": article.source_id, "url": article.url, "quote": article.title}


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


HEADLINE_PROMPT = """
Write only a headline, for a story whose other sentences are already written.
Return ONLY a JSON object, no prose: {"headline": string, under 12 words}
"""


def _ask_for_headline(draft: Draft, why: str, articles, sources, writer, style_guide) -> str:
    """One new headline from the writer, which is told what was wrong with the last one."""
    content = (list_articles(articles, sources) + "\n\nThe story:\n" + "\n".join(f"- {b}" for b in draft.bullets)
               + f"\n\nThis headline can't be used: {draft.headline}\n"
               + f"Why: {why}\n"
               + "Write a new headline that fixes this, using only facts found in the articles.")
    text = writer.complete(style_guide + "\n\n" + HEADLINE_PROMPT, [{"role": "user", "content": content}])
    headline = json.loads(text[text.find("{") : text.rfind("}") + 1])["headline"]
    if not isinstance(headline, str) or not headline.strip():
        raise ValueError("no headline in model output")
    return headline.strip()


def _check_headline(headline: str, rejected: str, articles, sources, banned, writer) -> tuple[str, dict]:
    """Why a rewritten headline can't be used, or "" with the record of its check."""
    if _words(headline) == _words(rejected):  # asking again about the same words could just get lucky
        return "same as the rejected one", {}
    bad = unsupported_numbers(headline, " ".join(a.title + " " + a.summary for a in articles))
    if bad:
        return "numbers not in sources: " + ", ".join(sorted(bad)), {}
    words = lint(headline, banned)
    if words:
        return BANNED_REASON + ", ".join(words), {}
    if not writer.checks_facts:
        return "", {"status": "numbers-only", "sources": []}
    try:
        verdict = _verify_with_model(writer, [_named(HEADLINE, headline)], articles, sources)[1]
    except Exception as exc:  # the first one was wrong, so an unchecked second one isn't published
        return f"model check failed ({exc.__class__.__name__})", {}
    if not verdict["supported"]:
        return "model: " + str(verdict.get("reason", "not supported")), {}
    return "", {"status": "model-supported", "sources": verdict["evidence"]}


def replace_headline(draft: Draft, articles, sources, banned, writer, style_guide) -> Draft:
    """Give a story whose headline broke the style guide or failed the fact check a new one, and keep its checked
    bullets. The writer gets one try. After that the story runs under an outlet's title."""
    rejected, checks = draft.headline, draft.checks
    why = next(d["reason"] for d in checks["dropped"] if _is_headline(d, rejected))
    try:
        headline = _ask_for_headline(draft, why, articles, sources, writer, style_guide)
    except Exception as exc:  # there is no second headline to log as removed, only this note
        problem = f"rewrite failed ({exc.__class__.__name__})"
    else:
        checks["checked"] += 1
        problem, record = _check_headline(headline, rejected, articles, sources, banned, writer)
        if not problem:
            draft.headline = headline
            checks["headline"] = {"from": "rewrite", **record}
            return draft
        checks["dropped"].append({"text": headline, "reason": "headline, second try: " + problem})
    article = plainest_title(articles, sources, banned)
    draft.headline = article.title
    checks["headline"] = {"from": "outlet", "status": "unchecked", "note": problem,
                          "sources": [_title_source(article)]}
    return draft


def write_story(articles, sources, banned, writer=None, style_guide="") -> Draft:
    replaced = None  # why the model's draft isn't used
    if writer is not None:
        try:
            draft, broke_style = draft_from_writer(writer, style_guide, articles, sources, banned)
        except NoUsableDraft as exc:
            print(f"  using fallback: {exc}")
            replaced = {"reason": str(exc), "dropped": exc.dropped}
        except Exception as exc:  # API errors shouldn't kill the edition
            print(f"  writer error, using fallback: {exc}")
            replaced = {"reason": f"writer error ({exc.__class__.__name__})", "dropped": []}
        else:
            draft = check_facts(draft, articles, sources, writer, broke_style)
            if draft.bullets and not draft.checks["headline_ok"]:
                return replace_headline(draft, articles, sources, banned, writer, style_guide)
            if draft.bullets:
                return draft
            replaced = {"reason": "every bullet failed the fact check", "dropped": draft.checks["dropped"]}
    story = check_facts(fallback(articles, sources, banned), articles, sources)
    if replaced:
        story.checks["replaced_draft"] = replaced
    return story
