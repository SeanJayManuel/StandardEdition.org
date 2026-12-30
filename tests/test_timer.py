"""The Cloudflare timer that starts both daily runs, and GitHub's backup for it."""

import json
import re
import subprocess
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import yaml

from standardedition import config

TIMER = config.ROOT / "timer"


def node(script):
    done = subprocess.run(["node", "--input-type=module", "-e", script], cwd=TIMER, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_runs_start_twice_a_day_at_the_same_eastern_time_all_year():
    crons = json.loads(re.sub(r"^\s*//.*$", "", (TIMER / "wrangler.jsonc").read_text(), flags=re.M))["triggers"]["crons"]
    assert len(crons) == 1
    minute, hours, *rest = crons[0].split()
    assert rest == ["*", "*", "*"]
    day = datetime(2027, 1, 1, tzinfo=timezone.utc)
    times = [day + timedelta(days=d, hours=int(h), minutes=int(minute)) for d in range(365) for h in hours.split(",")]
    kept = node('import { isStartTime } from "./timer.js"; console.log(JSON.stringify('
                + json.dumps([int(t.timestamp() * 1000) for t in times]) + ".filter(isStartTime)))")
    starts = [datetime.fromtimestamp(ms / 1000, timezone.utc) for ms in kept]
    assert len(starts) == 365 * 2
    eastern = [t.astimezone(ZoneInfo("America/New_York")) for t in starts]
    assert {t.strftime("%H:%M") for t in eastern} == {"05:40", "16:40"}
    # Editions are dated in UTC, so both runs have to fall on the reader's own date.
    assert all(utc.date() == local.date() for utc, local in zip(starts, eastern))


def attempts(statuses):
    return node("""
      import { startRun } from "./timer.js";
      const statuses = %s, asked = [];
      globalThis.fetch = async (url, init) => { asked.push([url, init]); return new Response(null, { status: statuses[asked.length - 1] }); };
      let failed = false;
      try { await startRun("secret", 0); } catch { failed = true; }
      console.log(JSON.stringify({ failed, asked }));
    """ % json.dumps(statuses))


def test_the_timer_starts_the_workflow_on_main():
    result = attempts([204])
    [(url, init)] = result["asked"]
    assert not result["failed"] and url.endswith("/actions/workflows/nightly.yml/dispatches")
    assert init["method"] == "POST" and json.loads(init["body"]) == {"ref": "main"}
    assert init["headers"]["authorization"] == "Bearer secret"


def test_the_timer_tries_again_when_github_is_down_but_not_with_a_bad_token():
    assert not (result := attempts([502, 204]))["failed"] and len(result["asked"]) == 2
    assert (result := attempts([503, 503, 503]))["failed"] and len(result["asked"]) == 3
    assert (result := attempts([401]))["failed"] and len(result["asked"]) == 1


def test_githubs_schedule_only_builds_when_the_timer_did_not():
    jobs = yaml.safe_load((config.ROOT / ".github/workflows/nightly.yml").read_text())["jobs"]
    assert jobs["timer"]["permissions"] == {"actions": "read"}
    assert jobs["build"]["needs"] == "timer"
    assert "github.event_name != 'schedule' || needs.timer.outputs.missed == 'true'" in jobs["build"]["if"]
    assert "needs.timer.outputs.missed == 'true'" in jobs["alert"]["if"]
