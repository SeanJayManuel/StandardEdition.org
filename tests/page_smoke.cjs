// Runs the exported page in jsdom and reports what a reader would see.
//   node tests/page_smoke.cjs <index.html> <url> [ok|missing|down] [saved settings]
// Scripts run for real, so this exercises web/app.js against the published
// payload. The next argument says how research.json answers: from the file
// beside the page, with a 404, or not at all. The last is the settings already
// saved in this browser. Output is JSON for tests/test_published_site.py.
const fs = require("fs");
const path = require("path");
const { JSDOM, VirtualConsole } = require("jsdom");

const [html, url, research = "ok", saved] = [fs.readFileSync(process.argv[2], "utf8"), process.argv[3], process.argv[4], process.argv[5]];
const dir = path.dirname(process.argv[2]);
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => errors.push(String(e.detail || e)));
vc.on("error", (e) => errors.push(String(e)));

let scrolledTo = null;
const fetched = [];
const dom = new JSDOM(html, {
  url, runScripts: "dangerously", pretendToBeVisual: true, virtualConsole: vc,
  beforeParse(window) {
    if (saved !== undefined) window.localStorage.setItem("standardedition.prefs.v3", saved);
    window.scrollTo = () => {};
    window.HTMLElement.prototype.scrollIntoView = function () { scrolledTo = this; };
    window.fetch = (file) => {
      fetched.push(String(file));
      if (research === "down") return Promise.reject(new Error("offline"));
      if (research === "missing") return Promise.resolve({ ok: false, status: 404 });
      return Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(fs.readFileSync(path.join(dir, String(file)), "utf8"))) });
    };
  },
});
const { document, Event } = dom.window;
const byId = (id) => document.getElementById(id);
const text = (n) => (n ? n.textContent : null);
const texts = (selector) => [...document.querySelectorAll(selector)].map((n) => n.textContent);
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
// Sliders and typing wait for the reader to pause before the views rebuild.
const settle = () => new Promise((resolve) => setTimeout(resolve, 200));

function see() {
  const stack = document.querySelector("#score-chart .stack");
  return {
    lede: text(byId("lede")),
    sublede: text(byId("sublede")),
    showing: text(byId("showing")),
    feedUrl: byId("feed-url").value,
    leftOutSummary: text(document.querySelector("#left-out summary")),
    leftOutAllSummary: text(document.querySelector("#left-out-all summary")),
    leftOutGroups: texts("#left-out h3"),
    leftOut: [...document.querySelectorAll("#left-out .left-story")].map((n) => ({
      headline: text(n.querySelector("h4")), why: text(n.querySelector(".why")),
      bullets: n.querySelectorAll(".bullets li").length, sources: n.querySelectorAll(".source-line a").length,
    })),
    scoreLine: text(document.querySelector("#all .score")),
    chartLabel: stack && stack.getAttribute("aria-label"),
    chartWidths: stack && [...stack.querySelectorAll("i")].map((n) => parseFloat(n.style.width)),
    chartNote: text(byId("chart-weights")),
    weightsYours: byId("weights-yours").hidden ? null : text(byId("weights-yours")),
    weightsNow: text(byId("weights-now")),
    thresholdHint: text(byId("threshold-hint")),
    sliders: [...document.querySelectorAll("#weight-controls input")].map((n) => Number(n.value)),
    shares: texts("#weight-controls .pct"),
    recipeName: byId("recipe-name").value,
    recipeNote: byId("recipe-note").hidden ? null : text(byId("recipe-note")),
    recipeLink: byId("recipe-link").value,
  };
}

async function main() {
  await tick(); await tick(); await tick();
  const docs = [...document.querySelectorAll("#param-table code")].map((n) => n.textContent.split("=")[0]);
  const anchors = [...document.querySelectorAll("[id^='story-']")].map((n) => n.id);
  const loaded = see();
  const gapSides = document.querySelectorAll(".side.gap").length;
  const oneSide = [...document.querySelectorAll("#one-side .quick a")].map((n) => n.getAttribute("href"));
  const threshold = byId("threshold-strict");
  threshold.checked = true;
  threshold.dispatchEvent(new Event("change"));
  const strict = see();

  const report = {
    errors,
    lede: byId("lede").textContent, ledeHidden: byId("lede").className === "sr-only",
    spotlight: document.querySelectorAll("#spotlight article.story, #spot-rest article.story").length,
    anchors,
    duplicates: anchors.filter((id, i) => anchors.indexOf(id) !== i),
    scrolledTo: scrolledTo && scrolledTo.id,
    scrolledToHidden: !!(scrolledTo && scrolledTo.closest("[hidden]")),
    closes: texts("#closes-list li"),
    closesHidden: byId("closes").hidden,
    stockLink: text(byId("stock-link")),
    closesView: byId("closes").closest(".view").id,
    closesTitle: text(byId("closes-title")),
    fredNotice: byId("fred-notice").closest("[hidden]") ? null : text(byId("fred-notice")),
    closeDates: texts("#closes-list .close-date"),
    ledgerLede: text(byId("ledger-lede")),
    ledgerRows: document.querySelectorAll("#ledger-out tbody tr").length,
    ledgerIn: text(byId("ledger-in")),
    ledgerRules: document.querySelectorAll("#ledger-rules li").length,
    dataLink: !!document.querySelector("#data-line a"),
    feedUrl: byId("feed-url").value,
    docs,
    sideColumns: texts("#story-page .side-col h3"),
    leadLink: document.querySelector("#spotlight .meta a") && document.querySelector("#spotlight .meta a").getAttribute("href"),
    storyTitle: byId("view-story").hidden ? null : text(byId("story-title")),
    storyNote: text(byId("story-note")),
    storyScore: text(document.querySelector("#story-page .score")),
    title: document.title,
    notices: texts("#notices .notice"),
    savedNote: byId("saved-note").hidden ? null : text(byId("saved-note")),
    sourceRows: [...document.querySelectorAll("#source-table tr")].map((tr) => ({
      text: tr.textContent, links: [...tr.querySelectorAll("a")].map((a) => a.getAttribute("href")) })),
    healthText: document.getElementById("coverage-health").textContent,
    ratingCredit: !document.getElementById("rating-credit").hidden,
    footLinks: document.querySelectorAll(".foot-links a").length,
    socialImage: document.querySelector('meta[property="og:image"]').content,
    contactEmail: byId("contact-email").hidden ? null : text(byId("contact-email")),
    tabCount: document.querySelectorAll(".tabs a").length,
    sideSaid: texts("#story-page .side-said"),
    storyHeads: texts("#story-page h2"),
    storyLines: texts("#story-page .sheet-head p"),
    storySides: texts("#story-page .side-col .who"),
    outlets: [...document.querySelectorAll("#outlet-list .outlet")].map((n) => ({
      name: text(n.querySelector("h3")), group: text(n.closest(".sheet").querySelector("h2")),
      owner: text(n.querySelector(".owner")), link: n.querySelector(".owner a") && n.querySelector(".owner a").href,
      ratio: text(n.querySelector(".ratio")), items: [...n.querySelectorAll("li")].map((x) => x.textContent),
      labels: [...n.querySelectorAll(".label")].map((x) => x.textContent) })),
    ownerNote: !byId("owner-note").hidden,
    storyOwners: texts("#story-page .owner"),
    sharedOwners: texts("#story-page .shared-owner"),
    wrongLink: document.querySelector("#story-page .story-wrong a") && document.querySelector("#story-page .story-wrong a").href,
    relatedLinks: document.querySelectorAll("#story-page .related a").length,
    symbols: [...document.querySelectorAll("#view-today .symbol")].map((n) => ({
      name: text(n.querySelector(".symbol-name")), drawn: !!n.querySelector("svg > *"),
      hidden: n.querySelector(".symbol-art").getAttribute("aria-hidden") })),
    symbolKey: [...document.querySelectorAll("#symbol-key > div")].map((n) => ({ name: text(n.querySelector("dt")), drawn: !!n.querySelector("svg > *") })),
    moreOn: [...document.querySelectorAll("#view-today .more-on")].map((n) => ({
      label: text(n.querySelector("summary")), open: n.open,
      links: [...n.querySelectorAll("a")].map((a) => a.getAttribute("href")) })),
    branches: [...document.querySelectorAll("#view-today .branch")].map((n) => ({
      name: text(n.querySelector(".branch-name")), note: text(n.querySelector(".branch-note")), open: n.open,
      links: n.querySelectorAll("li a").length, spoken: n.querySelector(".scale").getAttribute("aria-label") })),
    leadHeadline: text(document.querySelector("#spotlight .headline")),
    subjectCoverage: texts("#view-today .subject-coverage > p"),
    leadCounts: texts("#spotlight .scale-counts span"),
    leadOwn: text(document.querySelector("#spotlight .meta .coverage")),
    oneSideNote: text(document.querySelector("#one-side .row-note")),
    summaries: document.querySelectorAll("#spotlight .what, #spot-rest .what").length,
    gapSides,
    oneSide,
    settings: dom.window.EditionCore.SETTINGS.map((x) => x.name),
    loaded,
    strict,
    anchoredLeftOut: document.querySelectorAll(".left-out [id^='story-']").length,
    recipes: [...document.querySelectorAll("#recipe-list a")].map((a) => a.getAttribute("href")),
    leadHeading: document.querySelector("#spotlight .headline") && document.querySelector("#spotlight .headline").tagName,
    topicLinks: [...document.querySelectorAll("#topic-jump a")].map((a) => a.getAttribute("href")),
    topicNames: texts("#topic-jump a"),
    themeColor: document.querySelector('meta[name="theme-color"]').content,
    themePressed: byId("theme-toggle").getAttribute("aria-pressed"),
    allSummary: text(byId("all-summary")),
    researchLookup: byId("lookup-q").value,
    researchQuery: byId("rec-q").value,
    researchUncovered: byId("rec-uncovered").checked,
    recCount: text(byId("rec-count")),
    address: dom.window.location.href,
  };

  // Developing stories: nothing is fetched until a reader asks.
  const toggle = document.querySelector("#all .earlier-toggle");
  report.earlierButtons = document.querySelectorAll("#all .earlier-toggle").length;
  report.fetchedOnLoad = fetched.length;
  if (toggle) {
    toggle.click();
    await tick(); await tick(); await tick();
    const box = toggle.closest("article").querySelector(".earlier");
    report.earlier = {
      days: [...box.querySelectorAll(".earlier-day")].map((n) => ({
        when: text(n.querySelector(".topic")), headline: text(n.querySelector("h4")),
        bullets: n.querySelectorAll(".bullets li").length, sources: n.querySelectorAll(".source-line a").length,
      })),
      message: text(box.querySelector(".hint")),
      open: !box.hidden,
      fetched: fetched.length,
    };
  }

  // Controls, last, so the reports above show the page as loaded.
  const slider = byId("weight-record");
  slider.value = "100";
  slider.dispatchEvent(new Event("input"));
  await settle();
  report.slid = see();
  byId("recipe-name").value = "  My   mix ";
  byId("recipe-name").dispatchEvent(new Event("input"));
  await settle();
  report.named = see();
  byId("copy-recipe").click();
  report.copyStatus = text(byId("recipe-status"));
  report.savedQuery = dom.window.localStorage.getItem("standardedition.prefs.v3");
  byId("reset").click();
  report.reset = see();
  report.undoOffered = !byId("undo-reset").hidden;
  byId("undo-reset").click();
  report.undone = see();
  report.undoGone = byId("undo-reset").hidden;
  byId("reset").click();
  const inUse = byId("weight-record");
  ["breadth", "coverage", "diversity", "record"].forEach((k) => {
    byId("weight-" + k).value = "0";
    byId("weight-" + k).dispatchEvent(new Event("input"));
  });
  await settle();
  report.allZero = see();
  report.sliderKept = document.body.contains(inUse);

  console.log(JSON.stringify(report));
  dom.window.close();
}

main();
