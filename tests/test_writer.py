"""What happens to a writer's text: every writer goes through the same parsing,
retries, linting and fact check, so these use scripted replies."""

import io
import json
from types import SimpleNamespace

import pytest

from standardedition import config
from standardedition.db import Article
from standardedition.pipeline import pick_writer
from standardedition.rewrite import (
    VERIFY_PROMPT, ClaudeWriter, FailedReply, LocalWriter, MockWriter, lint, load_banned,
    outlet_credits, write_story,
)
from standardedition.sources import load_sources

SOURCES = load_sources(config.FIXTURE_SOURCES_PATH)
BANNED = load_banned(config.BANNED_WORDS_PATH)
ARTS = [Article("capital-wire", "https://x/1", "Westmark adds 14,200 jobs in October",
                "Unemployment held at 4.1% as Westmark added 14,200 jobs.", "2026-11-04T12:00:00+00:00")]
GOOD = {"headline": "Westmark adds 14,200 jobs", "bullets": ["Unemployment held at 4.1%."], "whats_next": None, "topic": "economy"}


class Scripted:
    model = "test-model"
    checks_facts = False

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def complete(self, system, messages, max_tokens=800):
        self.calls.append((system, list(messages)))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)


# Three outlets, with the best title last and a banned word in the one that would beat it.
def titled(source_id, title):
    return Article(source_id, f"https://x/{source_id}", title, ARTS[0].summary, ARTS[0].published_at)


PLAIN = titled("national-courier", "Westmark employers add 14,200 jobs, state says")
MIXED = [titled("heartland-post", "Jobs up 14,200"), titled("capital-wire", f"A {BANNED[0]} 14,200 jobs"), PLAIN]
PLAIN_SOURCE = {"source_id": "national-courier", "url": PLAIN.url, "quote": PLAIN.title}


def write(writer, articles=ARTS):
    return write_story(articles, SOURCES, BANNED, writer, "STYLE GUIDE")


def test_style_guide_and_output_rules_reach_the_writer():
    w = Scripted(GOOD)
    d = write(w)
    system = w.calls[0][0]
    assert system.startswith("STYLE GUIDE") and "Return ONLY a JSON object" in system
    assert d.headline == GOOD["headline"] and d.written_by == "test-model"


def test_json_is_found_inside_chatter():
    assert write(Scripted("Sure! " + json.dumps(GOOD) + " Done.")).written_by == "test-model"


def test_unparseable_reply_gets_one_retry():
    w = Scripted("not json", GOOD)
    assert write(w).written_by == "test-model" and len(w.calls) == 2
    assert "not valid JSON" in w.calls[1][1][-1]["content"]


def test_two_unparseable_replies_use_the_fallback():
    assert write(Scripted("no", "still no")).written_by == "fallback"


def test_banned_word_gets_one_retry_naming_it():
    bad = dict(GOOD, bullets=[f"Unemployment held at 4.1%, a {BANNED[0]} result."])
    w = Scripted(bad, GOOD)
    assert write(w).bullets == GOOD["bullets"]
    assert BANNED[0] in w.calls[1][1][-1]["content"]


LOADED = f"Unemployment held at 4.1%, a {BANNED[0]} result."
BANS = f"words the style guide bans: {BANNED[0]}"


def test_story_with_no_clean_bullet_uses_the_fallback_and_says_why(capsys):
    d = write(Scripted(dict(GOOD, bullets=[LOADED]), "not json"))
    assert d.written_by == "fallback"
    assert d.checks["replaced_draft"] == {
        "reason": "no usable draft: broke the style guide, then unreadable reply",
        "dropped": [{"text": LOADED, "reason": BANS}]}
    out = capsys.readouterr().out
    assert BANS in out and "unreadable reply" in out and "using fallback" in out


def test_retry_quotes_the_line_that_broke_the_rule():
    w = Scripted(dict(GOOD, bullets=[*GOOD["bullets"], LOADED]), GOOD)
    d = write(w)
    asked = w.calls[1][1][-1]["content"]
    assert LOADED in asked and BANS in asked and GOOD["bullets"][0] not in asked
    assert d.checks["dropped"] == []  # the second draft replaced the first


def test_only_the_lines_that_break_the_style_guide_twice_are_removed():
    bad = dict(GOOD, bullets=[LOADED, *GOOD["bullets"], "Capital Wire reports that jobs grew."],
               whats_next=f"A {BANNED[0]} vote is due.")
    d = write(Scripted(bad, bad))
    assert d.written_by == "test-model" and d.headline == GOOD["headline"]
    assert d.bullets == GOOD["bullets"] and d.whats_next is None
    assert d.checks["dropped"] == [
        {"text": LOADED, "reason": BANS},
        {"text": "Capital Wire reports that jobs grew.", "reason": "credits a news outlet"},
        {"text": bad["whats_next"], "reason": f"what's next: {BANS}"}]
    assert d.checks["checked"] == 5


def test_a_loaded_side_line_does_not_cost_the_story():
    articles = [Article(s, f"https://x/{s}", "Jobs rise", "Jobs rose.", "2026-11-04") for s in ("left", "center", "right")]
    sources = {s: SimpleNamespace(name=s, lean=s, type="national", topic=None) for s in ("left", "center", "right")}
    bad = dict(GOOD, headline="Jobs rise", bullets=["Jobs rose."],
               sides={"left": [LOADED], "center": ["Jobs rose."], "right": ["Jobs went up."]})
    d = write_story(articles, sources, BANNED, Scripted(bad, bad))
    assert d.written_by == "test-model" and d.sides == {"center": ["Jobs rose."], "right": ["Jobs went up."]}
    assert d.checks["dropped"] == [{"text": LOADED, "reason": f"left: {BANS}"}]


def test_a_loaded_headline_is_written_again_and_the_bullets_stay():
    bad = dict(GOOD, headline=f"Westmark adds {BANNED[0]} 14,200 jobs")
    w = checked(bad, bad, verdicts(True), {"headline": GOOD["headline"]}, verdicts(True))
    d = write(w)
    assert w.replies == [] and d.written_by == "test-model"
    assert d.headline == GOOD["headline"] and d.bullets == GOOD["bullets"]
    assert "Headline:" not in w.calls[2][1][0]["content"]  # already out, so the model isn't asked
    assert BANS in w.calls[3][1][0]["content"]
    assert d.checks["dropped"] == [{"text": bad["headline"], "reason": f"headline: {BANS}"}]
    assert d.checks["headline"]["from"] == "rewrite"


@pytest.mark.parametrize("second", ["not json", FailedReply("refusal", retry=False)])
def test_first_draft_is_kept_when_the_retry_cannot_be_read(second):
    d = write(Scripted(dict(GOOD, bullets=[LOADED, *GOOD["bullets"]]), second))
    assert d.written_by == "test-model" and d.bullets == GOOD["bullets"]


def test_act_of_war_is_not_the_banned_war_on():
    assert lint("The mayor called it an act of war on Monday.", BANNED) == []
    assert lint("The mayor began a war on parking.", BANNED) == ["war on"]


@pytest.mark.parametrize("bullet", [
    "According to The Guardian, Reed has clashed with Hegseth.",
    "Al Jazeera reports that the summons addresses civilian harm.",
    "The hearing is scheduled, the Guardian reported.",
    "The hearing is scheduled, according to UPI.",
    "The hearing is scheduled, according to officials cited by the Guardian.",
    "The Guardian attributed the hearing to a dispute over Iran.",
])
def test_writer_retries_outlet_credit_but_keeps_the_speaker(bullet):
    sources = load_sources(config.SOURCES_PATH)
    articles = [Article(sid, f"https://example.test/{sid}", "Reed calls a hearing", "", "2026-12-22")
                for sid in ("guardian-us", "al-jazeera", "upi")]
    good = dict(GOOD, headline="Reed calls a hearing", bullets=["The hearing will focus on Iran, according to Reed."])
    writer = Scripted(dict(good, bullets=[bullet]), good)
    draft = write_story(articles, sources, BANNED, writer)
    assert draft.bullets == good["bullets"]
    assert "outlet" in writer.calls[1][1][-1]["content"]
    assert draft.checks["claims"][0]["text"] == good["bullets"][0]


def test_outlet_as_subject_and_official_attribution_are_allowed():
    good = dict(GOOD, bullets=["Capital Wire hired a new editor.",
                               "Unemployment held at 4.1%, according to the Westmark Department of Labor."])
    assert write(Scripted(good)).bullets == good["bullets"]


@pytest.mark.parametrize("line", [
    "Sen. Hill said the vote was delayed.",
    "Leaders on Capitol Hill said a deal was close.",
    "Investigators who sought the reason found a faulty valve.",
])
def test_names_shared_with_an_outlet_are_not_credits(line):
    credits = outlet_credits(load_sources(config.SOURCES_PATH))
    assert not credits.search(line)
    assert credits.search("The Hill said the vote was delayed.") and credits.search("Reason found a faulty valve.")


def test_repeated_outlet_attribution_uses_the_fallback():
    bad = dict(GOOD, bullets=["Capital Wire reports that unemployment held at 4.1%."])
    draft = write(Scripted(bad, bad))
    assert draft.written_by == "fallback" and draft.bullets == [ARTS[0].summary]


def test_fallback_skips_outlet_credit_without_stripping_the_qualification():
    attributed = Article("capital-wire", "https://example.test/a", "Jobs report",
                         "According to Capital Wire, unemployment fell.", "2026-12-22")
    draft = write_story([attributed, *ARTS], SOURCES, BANNED)
    assert draft.bullets == [ARTS[0].summary]


def test_only_five_bullets_are_kept():
    many = dict(GOOD, bullets=[f"Unemployment held at 4.1%, part {c}." for c in "abcdefg"])
    assert len(write(Scripted(many)).bullets) == 5


def test_old_topic_from_the_model_is_normalized():
    assert write(Scripted(dict(GOOD, topic="courts"))).topic == "government"


def test_writer_error_uses_the_fallback():
    d = write(Scripted(TimeoutError()))
    assert d.written_by == "fallback"
    assert d.checks["replaced_draft"] == {"reason": "writer error (TimeoutError)", "dropped": []}


def test_failed_fact_check_replaces_the_draft_and_says_why():
    unsourced = dict(GOOD, bullets=["Wages rose 99%."])
    d = write(Scripted(unsourced))
    assert d.written_by == "fallback"
    assert d.checks["replaced_draft"]["reason"] == "every bullet failed the fact check"
    assert d.checks["replaced_draft"]["dropped"][0]["text"] == "Wages rose 99%."


def verdicts(*supported, reason="the articles say otherwise"):
    return [{"n": i, "reason": reason, "supported": ok} for i, ok in enumerate(supported, 1)]


def checked(*replies):
    w = Scripted(*replies)
    w.checks_facts = True
    return w


WRONG = dict(GOOD, headline="Westmark governor adds 14,200 jobs")


def test_headline_and_whats_next_are_read_in_the_same_call_as_the_bullets():
    w = checked(dict(GOOD, whats_next="The next report is due in October."), verdicts(True, True, True))
    d = write(w)
    assert len(w.calls) == 2
    asked = w.calls[1][1][0]["content"]
    assert "2. What's next: The next report is due in October." in asked and f"3. Headline: {GOOD['headline']}" in asked
    assert d.headline == GOOD["headline"] and d.whats_next == "The next report is due in October."
    assert d.checks["headline_ok"] and d.checks["headline"] == {"from": "draft", "status": "model-supported", "sources": []}
    assert [c["text"] for c in d.checks["claims"]] == [*GOOD["bullets"], d.whats_next]
    assert d.checks["checked"] == 3 and d.checks["dropped"] == []


def test_rejected_headline_is_rewritten_once_and_keeps_the_bullets():
    w = checked(WRONG, verdicts(True, False, reason="No governor is mentioned"),
                {"headline": "Westmark employers add 14,200 jobs"},
                [{"n": 1, "supported": True, "sources": [{"article": 1, "quote": "Westmark added 14,200 jobs."}]}])
    d = write(w)
    assert d.headline == "Westmark employers add 14,200 jobs"
    assert d.bullets == GOOD["bullets"] and d.written_by == "test-model"
    system, asked = w.calls[2][0], w.calls[2][1][0]["content"]
    assert system.startswith("STYLE GUIDE")
    assert WRONG["headline"] in asked and "No governor is mentioned" in asked and GOOD["bullets"][0] in asked
    assert "1. Headline: Westmark employers add 14,200 jobs" in w.calls[3][1][0]["content"]
    assert d.checks["dropped"] == [{"text": WRONG["headline"], "reason": "headline: model: No governor is mentioned"}]
    assert d.checks["headline_ok"] is False and d.checks["checked"] == 3
    assert d.checks["headline"] == {"from": "rewrite", "status": "model-supported", "sources": [
        {"source_id": "capital-wire", "url": "https://x/1", "quote": "Westmark added 14,200 jobs."}]}


def test_headline_with_an_unsourced_number_is_rewritten_too():
    w = checked(dict(GOOD, headline="Westmark adds 99 jobs"), verdicts(True),
                {"headline": GOOD["headline"]}, verdicts(True))
    d = write(w)
    assert d.headline == GOOD["headline"] and d.written_by == "test-model"
    assert "Headline:" not in w.calls[1][1][0]["content"]  # already failed, so the model isn't asked
    assert d.checks["dropped"] == [{"text": "Westmark adds 99 jobs", "reason": "headline: numbers not in sources: 99"}]


@pytest.mark.parametrize("second, replies, problem", [
    ("Westmark mayor adds 14,200 jobs", [verdicts(False)], "model: the articles say otherwise"),
    ("Westmark adds 98 jobs", [], "numbers not in sources: 98"),
    (f"Westmark adds 14,200 {BANNED[0]} jobs", [], f"words the style guide bans: {BANNED[0]}"),
    (WRONG["headline"], [], "same as the rejected one"),
    ("Westmark Governor adds 14,200 jobs.", [], "same as the rejected one"),
    ("Westmark employers add 14,200 jobs", [TimeoutError()], "model check failed (TimeoutError)"),
])
def test_headline_that_fails_twice_becomes_an_outlets_title(second, replies, problem):
    w = checked(WRONG, verdicts(True, False), {"headline": second}, *replies)
    d = write(w, MIXED)
    assert w.replies == [] and d.headline == PLAIN.title
    assert d.bullets == GOOD["bullets"] and d.written_by == "test-model"
    assert [x["text"] for x in d.checks["dropped"]] == [WRONG["headline"], second]
    assert d.checks["dropped"][1]["reason"] == "headline, second try: " + problem
    assert d.checks["headline"] == {"from": "outlet", "status": "unchecked", "note": problem, "sources": [PLAIN_SOURCE]}


@pytest.mark.parametrize("reply", [TimeoutError(), FailedReply("refusal", retry=False), "no json", {"headline": None}])
def test_rewrite_that_never_arrives_uses_an_outlets_title(reply):
    d = write(checked(WRONG, verdicts(True, False), reply), MIXED)
    assert d.headline == PLAIN.title and d.bullets == GOOD["bullets"]
    assert d.checks["headline"]["note"].startswith("rewrite failed (") and len(d.checks["dropped"]) == 1


def test_fallback_story_records_whose_title_it_uses():
    d = write(None, MIXED)
    assert d.written_by == "fallback" and d.headline == PLAIN.title
    assert d.checks["headline"] == {"from": "outlet", "status": "numbers-only", "sources": [PLAIN_SOURCE]}


def test_the_model_writes_its_reason_before_its_verdict():
    assert VERIFY_PROMPT.index('"reason"') < VERIFY_PROMPT.index('"supported"')


def test_rejected_whats_next_is_dropped_and_logged():
    d = write(checked(dict(GOOD, whats_next="Lawmakers vote on Friday."), verdicts(True, False, True)))
    assert d.whats_next is None and d.headline == GOOD["headline"] and d.bullets == GOOD["bullets"]
    assert d.checks["dropped"] == [{"text": "Lawmakers vote on Friday.",
                                    "reason": "what's next: model: the articles say otherwise"}]


@pytest.mark.parametrize("reply", [TimeoutError(), "not json", verdicts(True)])  # the last one skips the headline
def test_failed_model_check_publishes_the_draft_and_says_so(reply):
    w = checked(dict(GOOD, whats_next="The next report is due in October."), reply)
    d = write(w)
    assert len(w.calls) == 2 and d.written_by == "test-model"
    assert (d.headline, d.bullets, d.whats_next) == (GOOD["headline"], GOOD["bullets"], "The next report is due in October.")
    assert "model check failed" in d.checks["method"] and d.checks["headline"]["status"] == "unchecked"
    assert [c["status"] for c in d.checks["claims"]] == ["unchecked", "unchecked"]


class FakeClaude:
    """Stands in for the SDK client. Replies are (text, stop_reason) pairs."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kw):
        self.calls.append({**kw, "messages": list(kw["messages"])})
        text, stop = self.replies.pop(0)
        return SimpleNamespace(
            content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=text)],
            stop_reason=stop, usage=SimpleNamespace(input_tokens=100, output_tokens=20))


def claude(*replies):
    client = FakeClaude(*replies)
    return ClaudeWriter("claude-test", client=client), client


SUPPORTED = '[{"n": 1, "supported": true}, {"n": 2, "supported": true}]'  # the bullet and the headline


def test_claude_writer_only_returns_text():
    w, client = claude(("hello", "end_turn"))
    assert w.complete("sys", [{"role": "user", "content": "hi"}], max_tokens=5) == "hello"
    assert client.calls == [{"model": "claude-test", "max_tokens": 5, "system": "sys",
                             "output_config": {"effort": "low"},
                             "messages": [{"role": "user", "content": "hi"}]}]


def test_story_and_fact_check_calls_use_low_effort_and_room_to_finish():
    w, client = claude((json.dumps(GOOD), "end_turn"), (SUPPORTED, "end_turn"))
    d = write(w)
    assert d.written_by == "claude-test" and d.checks["method"] == "numbers+model"
    assert [c["max_tokens"] for c in client.calls] == [8000, 8000]
    assert all(c["output_config"] == {"effort": "low"} for c in client.calls)


def test_truncated_reply_is_not_parsed_even_if_it_looks_complete(capsys):
    shorter = dict(GOOD, bullets=["Westmark added 14,200 jobs."])
    w, client = claude((json.dumps(GOOD), "max_tokens"), (json.dumps(shorter), "end_turn"), (SUPPORTED, "end_turn"))
    assert write(w).bullets == shorter["bullets"]
    assert len(client.calls[1]["messages"]) == 1  # the partial text isn't sent back
    assert "max_tokens" in capsys.readouterr().out


def test_two_truncated_replies_use_the_fallback():
    w, _ = claude(("{", "max_tokens"), ("{", "max_tokens"))
    assert write(w).written_by == "fallback"


def test_refusal_is_not_retried(capsys):
    w, client = claude((json.dumps(GOOD), "refusal"))
    assert write(w).written_by == "fallback"
    assert len(client.calls) == 1 and "refusal" in capsys.readouterr().out


def test_truncated_fact_check_is_logged_not_trusted():
    w, _ = claude((json.dumps(GOOD), "end_turn"), (SUPPORTED, "max_tokens"))
    d = write(w)
    assert d.written_by == "claude-test" and "model check failed: FailedReply" in d.checks["method"]


def test_failed_replies_still_count_toward_tokens():
    w, _ = claude((json.dumps(GOOD), "max_tokens"), (json.dumps(GOOD), "refusal"))
    assert w.usage is None
    write(w)
    assert w.usage == {"input_tokens": 200, "output_tokens": 40}


# A local server, spoken to through an injected opener: no sockets, no model.

class FakeServer:
    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        return io.BytesIO(json.dumps(self.replies.pop(0)).encode())


def reply(text, finish="stop", usage=(10, 5)):
    body = {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": finish}]}
    if usage:
        body["usage"] = {"prompt_tokens": usage[0], "completion_tokens": usage[1]}
    return body


def local(*replies):
    server = FakeServer(*replies)
    return LocalWriter("http://localhost:11434/", "llama3.2", opener=server), server


def test_local_writer_posts_a_chat_completion():
    w, server = local(reply("hello"))
    assert w.complete("sys", [{"role": "user", "content": "hi"}]) == "hello"
    request, timeout = server.requests[0]
    assert request.full_url == "http://localhost:11434/v1/chat/completions" and request.get_method() == "POST"
    assert request.get_header("Content-type") == "application/json" and timeout >= 60
    assert json.loads(request.data) == {
        "model": "llama3.2", "max_tokens": 2000,
        "messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}]}


def test_local_writer_gets_the_same_treatment_and_is_named_on_the_story():
    w, server = local(reply(json.dumps(GOOD)), reply(SUPPORTED))
    assert w.checks_facts
    d = write(w)
    assert d.written_by == "llama3.2" and d.checks["method"] == "numbers+model"
    assert len(server.requests) == 2 and w.usage == {"input_tokens": 20, "output_tokens": 10}


def test_local_truncated_reply_is_retried_and_filtered_reply_is_not():
    w, server = local(reply(json.dumps(GOOD), "length"), reply(json.dumps(GOOD)), reply(SUPPORTED))
    assert write(w).written_by == "llama3.2" and len(server.requests) == 3
    w, server = local(reply(json.dumps(GOOD), "content_filter"))
    assert write(w).written_by == "fallback" and len(server.requests) == 1


def test_local_server_that_reports_no_tokens_records_none_rather_than_zero():
    w, _ = local(reply("hello", usage=None))
    w.complete("sys", [{"role": "user", "content": "hi"}])
    assert w.usage is None


def test_local_server_failure_uses_the_fallback():
    def down(request, timeout):
        raise OSError("connection refused")

    assert write(LocalWriter("http://localhost:1", "m", opener=down)).written_by == "fallback"


def test_claude_writer_also_checks_facts_and_mock_does_not():
    assert ClaudeWriter("m", client=object()).checks_facts
    assert not pick_writer(True).checks_facts


def test_mock_writer_goes_through_the_same_parsing():
    w = MockWriter(config.FIXTURE_REWRITES_PATH, config.FIXTURE_ARTICLES_PATH)
    assert w.complete("sys", [{"role": "user", "content": "Title: nothing we know\n"}]) == ""
    assert write_story(ARTS, SOURCES, BANNED, w).written_by == "fallback"


def test_no_key_means_the_fallback_writer(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("SE_WRITER_URL", raising=False)
    assert pick_writer(False) is None


def test_writer_url_wins_over_an_anthropic_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("SE_WRITER_URL", "http://localhost:8080")
    monkeypatch.setenv("SE_WRITER_MODEL", "gemma")
    w = pick_writer(False)
    assert isinstance(w, LocalWriter) and w.model == "gemma"


def test_writer_url_without_a_model_stops_rather_than_publishing_a_blank_name(monkeypatch):
    monkeypatch.setenv("SE_WRITER_URL", "http://localhost:8080")
    monkeypatch.delenv("SE_WRITER_MODEL", raising=False)
    with pytest.raises(SystemExit, match="SE_WRITER_MODEL"):
        pick_writer(False)


@pytest.mark.parametrize('first', [
    'Sen. Ada Marlow announced her candidacy.',
    'Democratic Sen. Ada Marlow announced her candidacy.',
    'Dr. Jane Smith met U.S. officials in Washington, D.C.',
    'The rate rose to 4.1%.',
])
def test_fallback_preserves_abbreviations(first):
    article = Article('capital-wire', 'https://example.test/a', 'A public announcement',
                      first + ' Another announcement followed.', '2026-11-13')
    draft = write_story([article], SOURCES, [], writer=None)
    assert draft.bullets == [first]
