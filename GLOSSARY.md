# Glossary

**Edition**: one day's stories, sources and market closes (`standardedition/edition.py`). It has three forms: the database row set, the edition file and the page data.

**Edition file**: `archive/YYYY-MM-DD.json`, the public record of a run and the project's storage. The database can be rebuilt from these files.

**Page data**: `edition.json` and the JSON embedded in the page. What `web/core.js` and `web/app.js` read.

**Reader settings**: the query parameters that shape a page or feed. Declared once in `SETTINGS` in `web/core.js`.

**Recipe**: a settings link with a name (the `recipe` setting). Links only: no accounts, nothing stored by us.

**Score** and **lane**: how widely a story was covered, from its sources, and whether that puts it in the main list, the official list or neither. The only rules kept in both Python (`rubric.py`, for the pipeline) and JS (`core.js`, for readers who change settings); `tests/test_parity.py` keeps them equal.

**Big subject**: a name that at least 4 of an edition's stories are about (`standardedition/subjects.py`). It gets one place on the front page, and its other stories are listed under that one.

**Separate report**: an outlet's report of a story's news that grouping left out of the story. A side with one is never called missing (`standardedition/elsewhere.py`).

**Outlet check**: the search for an outlet's other reports before the Outlets page says a widely covered story wasn't found in its feed (`standardedition/outlets.py`).

**Overview** and **branch**: a headline and summary for a subject with 8 or more stories, and the fixed groups its stories are sorted into (`standardedition/overview.py`).

**Writer**: turns a prompt into text (`ClaudeWriter`, `MockWriter`). It knows nothing about stories; parsing, retries and linting apply to every writer.

**Inputs**: where a run gets articles and market closes (`LiveInputs`, `FixtureInputs`).

**Record / statement**: a government item with legal or statistical standing, which adds to the score, versus an institution describing its own work, which doesn't.

**Public API**: the versioned files under `api/v1/` on the site (`standardedition/public_api.py`) and the read-only MCP server at `/mcp` that reads them (`functions/mcp.js`). Documented in `docs/api.md`.
