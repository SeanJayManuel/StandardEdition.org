"""A source that fails for a passing reason is tried once more, after the others.
One bad minute at one outlet shouldn't leave its side of the day unknown."""

import http.client
import json
import ssl
import threading
import urllib.error
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from standardedition import ingest
from standardedition.ingest import fetch_all
from standardedition.sources import Source

RSS = (200, '<rss version="2.0"><channel><item><title>T</title><link>https://x.test/1</link></item></channel></rss>')
MALFORMED = (200, "<rss><channel><title>a & b</title></channel>")
ERROR_PAGE = "<html><body><p>Sorry & goodbye</body></html>"  # not XML, like many real ones
OPEN = (404, "")
DROP, HANG = "drop", "hang"


@pytest.fixture
def waits(monkeypatch):
    """The waits asked for, none of them real."""
    asked = []
    monkeypatch.setattr(ingest.time, "sleep", asked.append)
    return asked


@pytest.fixture
def site():
    """Starts a local site. Each path has a list of answers, given in turn; the last repeats."""
    servers, done = [], threading.Event()

    def start(pages):
        asked = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append((self.path, self.headers["User-Agent"]))
                answers = pages.get(self.path, [OPEN])
                answer = answers.pop(0) if len(answers) > 1 else answers[0]
                if answer == HANG:
                    done.wait()
                if answer in (DROP, HANG):
                    return
                status, body, *headers = answer
                self.send_response(status)
                for name, value in headers:
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}", asked

    yield start
    done.set()
    for server in servers:
        server.shutdown()
        server.server_close()


def feeds(url, *names, type_="national"):
    return {n: Source(id=n, name=n, url=f"{url}/{n}", lean="center", type=type_, fetcher="rss") for n in names}


def paths(asked):
    return [path for path, _ in asked]


@pytest.mark.parametrize("bad", [MALFORMED, DROP, (503, ERROR_PAGE), (500, ""), (429, ERROR_PAGE)])
def test_a_source_that_fails_then_works_is_read_after_the_others(site, waits, capsys, bad):
    url, asked = site({"/a": [bad, RSS], "/b": [RSS]})
    articles, health = fetch_all(feeds(url, "a", "b"))
    assert paths(asked) == ["/robots.txt", "/a", "/b", "/a"]
    assert {agent for _, agent in asked} == {ingest.USER_AGENT}
    assert waits == [10]
    assert [(h.source_id, h.ok, h.items, h.error) for h in health] == [("a", True, 1, None), ("b", True, 1, None)]
    assert [a.source_id for a in articles] == ["a", "b"]  # in the usual order
    assert "read on the second try: a" in capsys.readouterr().out


def test_a_source_that_fails_twice_is_down_with_its_last_error(site, waits, capsys):
    url, asked = site({"/a": [MALFORMED, (503, ERROR_PAGE), RSS]})
    articles, health = fetch_all(feeds(url, "a"))
    assert articles == [] and not health[0].ok and "503" in health[0].error
    assert paths(asked) == ["/robots.txt", "/a", "/a"]
    assert "second try" not in capsys.readouterr().out


def test_a_feed_that_hangs_is_given_up_on_and_tried_once_more(site, waits, monkeypatch):
    monkeypatch.setattr(ingest, "TIMEOUT", 0.05)
    url, asked = site({"/a": [HANG]})
    _, health = fetch_all(feeds(url, "a"))
    assert not health[0].ok and "timed out" in health[0].error
    assert paths(asked).count("/a") == 2


@pytest.mark.parametrize("pages, error", [
    ({"/a": [(403, ERROR_PAGE), RSS]}, "403"),
    ({"/a": [(404, ERROR_PAGE), RSS]}, "404"),
    ({"/a": [(302, "", ("Location", "/moved")), RSS], "/moved": [(403, ERROR_PAGE), RSS]}, "403"),
    ({"/robots.txt": [(200, "User-agent: *\nDisallow: /"), OPEN], "/a": [RSS]}, "asks bots not to read"),
    ({"/a": [(429, "", ("Retry-After", "31")), RSS]}, "429"),
    ({"/a": [(503, "", ("Retry-After", "Wed, 23 Dec 2026 07:28:00 GMT")), RSS]}, "503"),
])
def test_a_refusal_is_not_tried_again(site, waits, pages, error):
    url, asked = site(pages)
    _, health = fetch_all(feeds(url, "a"))
    assert not health[0].ok and error in health[0].error
    assert len(paths(asked)) == len(set(paths(asked))) and waits == []


def test_a_missing_key_is_not_tried_again(waits, monkeypatch):
    monkeypatch.delenv("CONGRESS_API_KEY", raising=False)
    src = Source(id="c", name="c", url="x", lean=None, type="primary", fetcher="congress")
    _, health = fetch_all({"c": src})
    assert "CONGRESS_API_KEY not set" in health[0].error and waits == []


def test_a_short_retry_after_is_waited_for(site, waits):
    url, _ = site({"/a": [(429, "", ("Retry-After", "25")), RSS], "/b": [MALFORMED, RSS]})
    _, health = fetch_all(feeds(url, "a", "b"))
    assert waits == [25] and all(h.ok for h in health)


def test_an_unreadable_robots_file_is_asked_for_again_before_the_feed(site, waits):
    url, asked = site({"/robots.txt": [(503, ""), OPEN], "/a": [RSS]})
    _, health = fetch_all(feeds(url, "a"))
    assert health[0].ok and paths(asked) == ["/robots.txt", "/robots.txt", "/a"]


def test_a_second_try_still_obeys_robots(site, waits):
    url, asked = site({"/robots.txt": [(503, ""), (200, "User-agent: *\nDisallow: /")], "/a": [RSS]})
    _, health = fetch_all(feeds(url, "a"))
    assert "asks bots not to read" in health[0].error and paths(asked) == ["/robots.txt"] * 2


def test_every_failed_source_gets_its_second_try(site, waits):
    names = [f"s{n}" for n in range(12)]
    url, _ = site({f"/{n}": [MALFORMED, RSS] for n in names})
    _, health = fetch_all(feeds(url, *names))
    assert all(h.ok for h in health) and waits == [10]


def test_an_official_feed_that_answers_with_an_error_is_not_a_quiet_day(site, waits):
    url, _ = site({"/a": [(503, "")]})
    _, health = fetch_all(feeds(url, "a", type_="primary"))
    assert not health[0].ok


@pytest.mark.parametrize("exc, wait", [
    (urllib.error.URLError(TimeoutError("timed out")), 0),
    (urllib.error.URLError(ssl.SSLCertVerificationError("expired")), None),
    (urllib.error.URLError("unknown url type: x"), None),
    (ValueError("unknown url type: 'x'"), None),
    (http.client.IncompleteRead(b""), 0),
    (http.client.BadStatusLine("?"), 0),
    (json.JSONDecodeError("Expecting value", "<html>", 0), 0),
])
def test_only_passing_problems_are_worth_another_try(monkeypatch, exc, wait):
    def broken(src, since):
        raise exc

    monkeypatch.setitem(ingest.FETCHERS, "federal_register", broken)
    src = Source(id="a", name="a", url="x", lean=None, type="primary", fetcher="federal_register")
    assert ingest.fetch_source(src, datetime.now(timezone.utc))[1].retry_after == wait


def sections(url):
    return {"a": Source(id="a", name="a", url=f"{url}/a", lean="right", type="national", fetcher="rss",
                        params={"extra_feeds": [f"{url}/b"]})}


OTHER = (200, RSS[1].replace("x.test/1", "x.test/2"))


def test_a_section_that_fails_then_works_is_read(site, waits, capsys):
    url, asked = site({"/a": [RSS], "/b": [(503, ERROR_PAGE), OTHER]})
    articles, health = fetch_all(sections(url))
    assert paths(asked) == ["/robots.txt", "/a", "/b", "/a", "/b"] and waits == [10]
    assert [a.url for a in articles] == ["https://x.test/1", "https://x.test/2"]
    assert health[0].ok and not health[0].error
    assert "read on the second try: a" in capsys.readouterr().out


def test_a_worse_second_try_loses_nothing(site, waits, capsys):
    url, _ = site({"/a": [RSS, DROP], "/b": [DROP]})
    articles, health = fetch_all(sections(url))
    assert [a.url for a in articles] == ["https://x.test/1"]
    assert health[0].ok and "/b" in health[0].error
    assert "second try" not in capsys.readouterr().out


def test_a_missing_section_is_not_tried_again(site, waits):
    url, _ = site({"/a": [RSS], "/b": [(404, ERROR_PAGE)]})
    _, health = fetch_all(sections(url))
    assert waits == [] and health[0].ok and "/b" in health[0].error
