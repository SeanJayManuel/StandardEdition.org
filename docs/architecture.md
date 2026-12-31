# Architecture

The product publishes a daily edition. Build-time Python work produces static files; reader settings run locally, with small Cloudflare functions for custom RSS and MCP. Keep expensive ingestion, grouping, and writing out of reader requests.

| Boundary | Responsibility | Main code |
| --- | --- | --- |
| Inputs | Fetch feeds or fictional fixtures, normalize articles and market closes | `inputs.py`, `ingest.py`, `markets.py` |
| Storage | Local SQLite working state, article identity, edition snapshots | `db.py`, `edition.py` |
| Selection | Group articles, join groups that split one event, find a missing side's or outlet's reports elsewhere, distinguish independent reports, score candidates | `cluster.py`, `same_event.py`, `elsewhere.py`, `outlets.py`, `reposts.py`, `rubric.py` |
| Writing | Generate summaries, validate output, retain verification evidence | `rewrite.py` |
| Publication | Archive complete editions, export HTML/data/feeds | `pipeline.py`, `export_static.py`, `render.py`, `public_api.py` |
| Reader | Settings, selection, routing, and accessible presentation | `web/core.js`, `web/app.js`, `web/blindspots.js`, `web/index.html`, `web/style.css` |
| Offline copy | Keeps the last edition a reader opened, for when there's no connection. Network first, and never handles feeds, `/mcp`, `/api/` or `/archive/` | `web/sw.js`, `web/brand/site.webmanifest`, filled in by `render.py` |
| Research | Searchable record/story index and historical source context | `research.py`, `search_index.py`, `web/core.js`, `web/search_cli.cjs`, `functions/mcp.js` |
| Timer | Starts the publishing workflow at 5:40 am and 4:40 pm Eastern | `timer/` |
| Edge | Read published data to serve custom feeds and MCP | `functions/` |

Paths in the table are under `standardedition/` unless qualified, except `web/`, `functions/` and `timer/`. [GLOSSARY.md](../GLOSSARY.md) defines the domain vocabulary.

## Contracts worth preserving

- Archive files are the published record and support rebuilding the working database. Schema changes need backward-compatible readers or an explicit version/migration, with restore tests. Preserve historical text and source context; current labels must not silently rewrite past evidence.
- A canonical URL is a link to a source, not necessarily the identity of an event. Successive government actions can share one URL.
- Reader selection is shared between the page and feeds. Python's build-time scoring is intentionally mirrored in JavaScript and protected by parity tests; change both with the ranking document.
- The page searches the whole research index. The MCP function can't: Cloudflare's free plan gives a request about 10 ms of CPU. So the export splits the index into small files under `internal/search/`, and the function reads only those a query needs. Both use the rules in `web/core.js`, which also writes the split, and `tests/test_search_index.py` checks that the answers match a plain search of the whole index. The files are private to the function and may change with it. Each `.txt` file carries the index's id and an end marker, so a file from another export or one cut short is an error and never "no coverage found".
- A coverage gap means an observation within the monitored feeds and time window. Unavailable or unmonitored sources are not evidence of absence.
- The blind-spot page and `feeds/blind-spots.xml` share one function (`blindspots` in `web/core.js`). The feed is a ready-made file and not a `/feed.xml` setting: its address works on any host, costs no function request, and can't be changed by a reader's settings, so it can't disagree with the page. The cost is that a reader can't combine it with their own settings; `/feed.xml` still carries one-sided stories for that.
- Verification must distinguish supported, rejected, and unchecked claims. Never infer successful verification from a missing verdict or missing citation.
- HTML and public data are untrusted-content boundaries: escape text, validate links, and avoid introducing HTML sinks for article/model text.
- Fixtures are fictional and deterministic, except `fixtures/archive/`, which holds exact copies of already published editions. Tests about a past day read those, because a later run can replace that day's file in `archive/`. Test changing external behavior with local stand-ins rather than live provider calls.

## Where to work

For a source or label, start in `sources.yaml` and `docs/labeling.md`. For scoring, start in `rubric.py`, `web/core.js`, and parity tests. For a UI change, read `DESIGN.md`, then the corresponding view and published-page tests. For archive/API changes, inspect both export and restore consumers before editing the schema.

The current directory structure is intentional. Prefer a focused module with a clear data contract over a service split or framework migration. If a change alters these boundaries, document the tradeoff in `docs/decisions/` with the implementation.
