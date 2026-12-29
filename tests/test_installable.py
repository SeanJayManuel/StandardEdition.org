"""The site installs like an app, and the last edition opens without a connection."""

import json
import math
import re
import subprocess

import pytest
from PIL import Image

from standardedition import config
from standardedition.render import render_service_worker
from tests.test_published_site import edition, jsdom, open_page, site, with_data  # noqa: F401  (shared fixture)

BASE = "https://example.org"
EDITION = "<!doctype html>\n<html lang=\"en\"><script>window.STANDARD_EDITION = {}</script>"
FILES = {"/offline/": b"offline page", "/brand/fonts/a.woff": b"font"}
ONLINE = {"/": {"body": EDITION}, "/offline/": {"body": "offline page"}, "/brand/fonts/a.woff": {"body": "font"}}


def run_worker(tmp_path, steps, script=None):
    worker = tmp_path / "sw.js"
    worker.write_text(script or render_service_worker(FILES))
    out = subprocess.run(["node", str(config.ROOT / "tests" / "worker_runner.cjs"), str(worker), json.dumps(steps)],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def saved_copy(site, tmp_path, **changes):
    """The page as the worker keeps it."""
    copy = with_data(site, tmp_path, **changes)
    page = (copy / "index.html").read_text()
    (copy / "index.html").write_text(page.replace("<html", "<html data-saved-copy", 1))
    return copy


# ---------- the manifest and icons

def test_manifest_is_published_linked_and_complete(site):
    html = (site / "index.html").read_text()
    assert '<link rel="manifest" href="brand/site.webmanifest">' in html
    manifest = json.loads((site / "brand/site.webmanifest").read_text())
    assert manifest["name"] == "The Standard Edition" and manifest["display"] == "standalone"
    # No marker in the address an installed copy opens: that would be tracking.
    assert manifest["start_url"] == manifest["scope"] == manifest["id"] == "/"
    purposes = {}
    for icon in manifest["icons"]:
        image = Image.open(site / icon["src"].lstrip("/"))
        assert f"{image.width}x{image.height}" == icon["sizes"] and image.format == "PNG"
        purposes.setdefault(icon.get("purpose", "any"), set()).add(image.width)
    assert purposes == {"any": {192, 512}, "maskable": {512}}


@pytest.mark.parametrize("name,reach", [("app-icon-192", 0.5), ("app-icon-512", 0.5), ("app-icon-maskable-512", 0.4)])
def test_the_letters_are_centred_and_nothing_crops_them(name, reach):
    """A phone may cut a maskable icon to a circle 80% as wide as the image."""
    image = Image.open(config.ROOT / "web/brand" / f"{name}.png").convert("RGB")
    size, grey = image.width, image.convert("L")
    assert image.getpixel((0, 0)) == (23, 24, 28)
    ink = [(x, y) for x in range(size) for y in range(size) if grey.getpixel((x, y)) > 40]
    for axis in (0, 1):
        low, high = min(p[axis] for p in ink), max(p[axis] for p in ink)
        assert abs(low - (size - 1 - high)) <= 2
    assert max(math.hypot(x + .5 - size / 2, y + .5 - size / 2) for x, y in ink) <= reach * size


# ---------- what the exporter writes

# Withdrawing the worker has to stay a one-line change, so nothing here may fail then.
@pytest.mark.skipif(not config.OFFLINE_COPY, reason="the worker is withdrawn")
def test_worker_names_only_files_the_site_has(site):
    worker = (site / "sw.js").read_text()
    assert "__VERSION__" not in worker and "__FILES__" not in worker
    files = json.loads(re.search(r"const FILES = (\[.*?\]);", worker).group(1))
    for path in files:
        assert (site / path.lstrip("/") / ("index.html" if path.endswith("/") else "")).is_file(), path
    html = (site / "index.html").read_text()
    assert set(re.findall(r"url\((/brand/fonts/[^)]+)\)", html)) <= set(files)
    # Nothing may keep an old worker between the site and the browser.
    assert "\n/sw.js\n  Cache-Control: no-store\n" in (site / "_headers").read_text()


def test_worker_changes_with_its_files_and_not_with_the_edition():
    version = lambda files: re.search(r'VERSION = "(\w{16})"', render_service_worker(files)).group(1)
    assert version(FILES) == version(dict(reversed(FILES.items())))
    assert version(FILES) != version({**FILES, "/offline/": b"new words"})


def test_worker_version_changes_with_its_own_code(tmp_path, monkeypatch):
    """Browsers keep old copies until the version changes, so a fix to the worker needs a new one."""
    from standardedition import render
    before = render_service_worker(FILES)
    (tmp_path / "sw.js").write_text((render.WEB / "sw.js").read_text() + "// a fix\n")
    monkeypatch.setattr(render, "WEB", tmp_path)
    found = [re.search(r'VERSION = "(\w{16})"', w).group(1) for w in (before, render_service_worker(FILES))]
    assert found[0] != found[1]


def test_offline_page_is_plain_and_not_in_search(site):
    page = (site / "offline/index.html").read_text()
    assert '<meta name="robots" content="noindex">' in page and "<script" not in page
    assert "isn’t saved on your device" in page and '<a href="/">read the last edition you opened</a>' in page
    assert "/offline/" not in (site / "sitemap.xml").read_text()


# ---------- what the worker does

def test_an_online_reader_always_gets_the_published_edition(tmp_path):
    newer = EDITION.replace("{}", '{"edition":"newer"}')
    run = run_worker(tmp_path, [
        {"network": ONLINE, "send": "install"}, {"send": "activate"},
        {"network": {"/?topics=tech": {"body": newer}}, "get": "/?topics=tech"},
        {"network": {}, "get": "/"},
    ])
    online, offline = run["steps"][2:]
    assert online["body"] == newer and online["asked"] == [["/?topics=tech", "no-cache"]]
    assert offline["body"] == newer.replace("<html", "<html data-saved-copy")  # kept, and marked as a copy
    assert run["stored"][online["caches"][0]].count("/") == 1 and not any("topics" in p for p in sum(run["stored"].values(), []))


def test_an_online_reader_gets_past_editions_and_stories_from_the_site(tmp_path):
    run = run_worker(tmp_path, [{"network": ONLINE, "send": "install"}] + [
        {"network": {path: {"body": f"page {path}"}}, "get": path}
        for path in ("/editions/", "/editions/2026-11-04/", "/editions/2026-11-04/stories/7/")])
    assert [s["body"] for s in run["steps"][1:]] == [
        "page /editions/", "page /editions/2026-11-04/", "page /editions/2026-11-04/stories/7/"]


@pytest.mark.parametrize("path", ["/", "/editions/2026-11-04/"])
def test_a_slow_connection_still_gets_the_published_page(tmp_path, path):
    """There's no time limit: it would show some online readers an old edition."""
    newer = EDITION.replace("{}", '{"edition":"newer"}')
    run = run_worker(tmp_path, [{"network": ONLINE, "send": "install"}, {"network": {path: {"body": newer, "slow": True}}, "get": path}])
    assert run["steps"][1]["body"] == newer


def test_the_first_visit_is_enough_to_read_offline(tmp_path):
    run = run_worker(tmp_path, [{"network": ONLINE, "send": "install"}, {"send": "activate"}, {"network": {}, "get": "/?threshold=strict"},
                                {"get": "/editions/"}, {"get": "/brand/fonts/a.woff", "mode": "cors"}])
    home, past, font = run["steps"][2:]
    assert "data-saved-copy" in home["body"]
    assert past["body"] == "offline page" and font["body"] == "font"


@pytest.mark.parametrize("path", ["/feed.xml", "/feed.xml?topics=economy&threshold=strict", "/feeds/tech.xml", "/mcp", "/mcp/",
                                  "/api/", "/api/docs.md", "/api/v1/latest.json", "/archive/", "/archive/2026-11-04.json",
                                  "/research.json", "/edition.json", "/story-index.json", "/sw.js", "https://other.example/"])
def test_feeds_data_and_functions_are_never_touched(tmp_path, path):
    steps = [{"network": {"*": {"body": EDITION}}, "get": path, "mode": mode} for mode in ("navigate", "cors")]
    run = run_worker(tmp_path, steps)
    assert all(s["handled"] is False and s["asked"] == [] for s in run["steps"]) and run["stored"] == {}


def test_only_a_real_edition_replaces_the_saved_one(tmp_path):
    bad = [{"body": EDITION, "status": 503}, {"body": "<html>Sign in to this network</html>"}, {"body": EDITION, "redirected": True}]
    steps = [{"network": ONLINE, "send": "install"}]
    for answer in bad:
        steps += [{"network": {"/": {**answer, "body": answer["body"] + "bad"}}, "get": "/"}, {"network": {}, "get": "/"}]
    steps.append({"network": ONLINE, "get": "/", "method": "POST"})
    run = run_worker(tmp_path, steps)["steps"]
    for online, offline in zip(run[1:-1:2], run[2:-1:2]):
        assert online["body"].endswith("bad") and not offline["body"].endswith("bad")  # passed on, not kept
    assert run[-1]["handled"] is False


def test_a_new_worker_takes_over_at_once_and_clears_old_copies(tmp_path):
    run = run_worker(tmp_path, [{"cache": ["standard-edition-old", "someone-elses"], "network": ONLINE, "send": "install"},
                                {"send": "activate"}])
    installed, active = run["steps"]
    assert installed["skipped"] == 1 and "standard-edition-old" in installed["caches"]
    assert active["claimed"] == 1 and "standard-edition-old" not in active["caches"]
    assert "someone-elses" in active["caches"] and len(active["caches"]) == 2


def test_a_worker_updated_during_an_outage_keeps_the_saved_edition(tmp_path):
    first, second = render_service_worker(FILES), render_service_worker({**FILES, "/offline/": b"new words"})
    down = {**ONLINE, "/": {"body": "Server error", "status": 500}}
    run = run_worker(tmp_path, [{"network": ONLINE, "send": "install"}, {"send": "activate"}, {"script": second},
                                {"network": down, "send": "install"}, {"send": "activate"}, {"network": {}, "get": "/"}], first)["steps"]
    assert run[3].get("failed") is None and run[3]["skipped"] == 2 and len(run[4]["caches"]) == 1
    assert run[4]["caches"] != run[1]["caches"] and run[5]["body"] == EDITION.replace("<html", "<html data-saved-copy")


def test_a_worker_that_cannot_save_its_files_does_not_replace_the_last_one(tmp_path):
    missing = {k: v for k, v in ONLINE.items() if k != "/offline/"}
    run = run_worker(tmp_path, [{"network": missing, "send": "install"}])["steps"][0]
    assert run["failed"] and run["skipped"] == 0


def test_withdrawing_the_worker_removes_it_and_its_copies(tmp_path, monkeypatch):
    from standardedition.export_static import main as export_main
    from standardedition.pipeline import main as pipeline_main
    monkeypatch.setattr(config, "OFFLINE_COPY", False)
    db = tmp_path / "t.db"
    pipeline_main(["run", "--fixtures", "--mock-llm", "--date", "2026-11-04", "--db", str(db)])
    export_main(["--out", str(tmp_path / "s"), "--db", str(db), "--sample", "--archive", str(tmp_path / "none")])
    run = run_worker(tmp_path, [{"cache": ["standard-edition-old", "someone-elses"], "send": "install"}, {"send": "activate"}],
                     (tmp_path / "s/sw.js").read_text())
    assert "fetch" not in run["handlers"]
    assert run["steps"][0]["skipped"] == 1 and run["steps"][1]["unregistered"] == 1
    assert run["steps"][1]["caches"] == ["someone-elses"]


# ---------- what the reader sees

@jsdom
def test_a_saved_copy_says_so_without_claiming_nothing_newer_exists(site, tmp_path):
    assert open_page(site, f"{BASE}/")["savedNote"] is None
    page = open_page(saved_copy(site, tmp_path, edition="2026-10-01", sample=False), f"{BASE}/#all-stories")
    assert page["errors"] == []
    assert page["savedNote"] == "This is a saved copy. We couldn't reach the site, so there may be a newer edition. Try again"
    assert not any("out of date" in n or "hasn't been published" in n for n in page["notices"])


@jsdom
def test_what_a_saved_copy_lacks_says_it_needs_a_connection(site, tmp_path):
    copy = saved_copy(site, tmp_path)
    assert open_page(copy, f"{BASE}/#research", "down")["recCount"].startswith("This needs a connection.")
    story = open_page(copy, f"{BASE}/#story-999999", "down")
    assert story["errors"] == [] and story["storyTitle"] == "This story didn't load"
    assert "Check your connection" in story["storyNote"]


@jsdom
def test_page_works_where_the_worker_is_missing_or_blocked(site):
    """The local preview has no /sw.js, and some browsers refuse workers outright."""
    script = r'''
const {JSDOM,VirtualConsole}=require('jsdom'), fs=require('fs');
const html=fs.readFileSync(process.argv[1],'utf8');
(async()=>{const out=[];for(const kind of ['missing','blocked']){
  const errors=[], asked=[], vc=new VirtualConsole();vc.on('jsdomError',e=>errors.push(String(e.detail||e)));
  const dom=new JSDOM(html,{url:'http://localhost:8000/',runScripts:'dangerously',virtualConsole:vc,beforeParse(w){
    w.scrollTo=()=>{};w.addEventListener('unhandledrejection',e=>errors.push(String(e.reason)));
    Object.defineProperty(w.navigator,'serviceWorker',{get(){if(kind==='blocked')throw new Error('SecurityError');
      return {register:(u)=>{asked.push(u);return Promise.reject(new Error('404'));}};}});}});
  await new Promise(r=>setTimeout(r,20));
  out.push({errors,asked,lede:dom.window.document.getElementById('lede').textContent});dom.window.close();}
console.log(JSON.stringify(out));})();
process.on('unhandledRejection',e=>{console.error(e);process.exit(1);});
'''
    run = subprocess.run(["node", "-e", script, str(site / "index.html")], cwd=config.ROOT, capture_output=True, text=True, check=True)
    missing, blocked = json.loads(run.stdout)
    assert missing["errors"] == blocked["errors"] == []
    assert missing["asked"] == ["/sw.js"] and missing["lede"] == blocked["lede"] != ""


@jsdom
def test_only_an_installed_site_reloads_after_hours_away(site):
    """An installed site has no reload button. In a browser tab, reloading is the reader's choice."""
    script = r'''
const {JSDOM,VirtualConsole}=require('jsdom'), fs=require('fs');
const html=fs.readFileSync(process.argv[1],'utf8'), out={}, wait=()=>new Promise(r=>setTimeout(r,20));
const cases={away:{},briefly:{open:5,away:0.01},soon:{away:1},tab:{installed:false},failing:{status:500},portal:{body:'Sign in'},offline:{status:0}};
(async()=>{for(const [name,x] of Object.entries(cases)){
  const {installed=true,open=0,away=5,status=200,body=html}=x;
  let reloads=0,hidden=false,clock=0;const vc=new VirtualConsole();vc.on('jsdomError',e=>{if(/navigation/.test(e.message))reloads++;});
  const dom=new JSDOM(html,{url:'https://news.example/#research',runScripts:'dangerously',pretendToBeVisual:true,virtualConsole:vc,beforeParse(w){
    const now=w.Date.now.bind(w.Date);w.Date.now=()=>now()+clock*3600000;
    w.scrollTo=()=>{};w.matchMedia=q=>({matches:installed&&q==='(display-mode: standalone)'});
    w.fetch=(u)=>u==='/'&&status?Promise.resolve({ok:status===200,text:()=>Promise.resolve(body)}):Promise.reject(new Error('offline'));
    Object.defineProperty(w.document,'hidden',{get:()=>hidden});
    Object.defineProperty(w.navigator,'serviceWorker',{value:{controller:{},register:()=>Promise.resolve()}});}});
  const w=dom.window, turn=(h)=>{hidden=h;w.document.dispatchEvent(new w.Event('visibilitychange'));};
  clock=open;w.document.getElementById('lookup-q').value='judge blocks rule';
  turn(true);clock+=away;turn(false);await wait();out[name]=[reloads,w.location.hash];w.close();}
console.log(JSON.stringify(out));})();
'''
    run = subprocess.run(["node", "-e", script, str(site / "index.html")], cwd=config.ROOT, capture_output=True, text=True, check=True)
    found = json.loads(run.stdout)
    assert found.pop("away") == [1, "#research?lookup=judge+blocks+rule"]  # what was typed comes back with the page
    # Open five hours but away for seconds, away an hour, in a tab, or with no edition to load: nothing is lost.
    assert {name: reloads for name, (reloads, _) in found.items()} == dict.fromkeys(
        ["briefly", "soon", "tab", "failing", "portal", "offline"], 0)


def test_local_preview_serves_the_icons_and_has_no_worker():
    from fastapi.testclient import TestClient
    from standardedition import web
    client = TestClient(web.app)
    assert client.get("/sw.js").status_code == 404
    assert client.get("/brand/site.webmanifest").json()["name"] == "The Standard Edition"
    assert client.get("/brand/app-icon-maskable-512.png").status_code == 200
