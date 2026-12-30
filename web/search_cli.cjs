// Splits the research index into the small files functions/mcp.js searches, for
// Python (standardedition/search_index.py). Reads the index on stdin and prints
// {"file name": "text"} as JSON.
//
// The words come from web/core.js, so the page and the function can't disagree.
// The order is fixed and nothing depends on the machine or the time: CI rebuilds
// these files somewhere else and compares every byte.
//
//   stories.json          counts, dates, each day's sources, and the first key in each list file
//   story-words-NN.txt    word -> the stories that use it
//   story-links-NN.txt    link -> the stories that cite it
//   stories-NNN.txt       the parts of each story an answer needs
//   records.json, record-words-NN.txt, records-NNN.txt    the same for government records
//
// A .txt file starts with its own name and the index's id, and ends with "end", so
// a stand-in page, a file from another export or one cut short can't pass for it. List
// files are sorted by key, one key a line, then a tab and its positions: base 36,
// each as the distance from the one before.
const { createHash } = require("node:crypto");
require("./core.js");

// Cloudflare's free plan allows 50 subrequests, and its docs don't say whether
// reading our own files counts. These keep the worst request under it:
//   claim or headline   2 + 16 word files + 1 link file + 20 stories = 39
//   link we know        2 + 1 link file + 40 files of stories citing it = 43
//   records             2 + 8 word files + 32 record files = 42
const STORY_WORD_FILES = 16;
const STORY_LINK_FILES = 16;
const RECORD_WORD_FILES = 8;
const RECORD_FILES = 32;
const STORY_FILES_A_LINK = 40; // a link's answer lists every story that cites it, with no limit
const STORIES_A_FILE = 32; // more once a link would pass STORY_FILES_A_LINK
const RECORDS_A_FILE = 32; // more once that would pass RECORD_FILES

const NOTE = "Internal to the MCP server, and may change at any time. Use /api/v1/ instead; see /api/docs.md.";

// Gives each different value a number, so a repeated source is written once.
function table() {
  const rows = [], seen = new Map();
  return { rows, number(value) {
    const key = JSON.stringify(value);
    if (!seen.has(key)) seen.set(key, rows.push(value) - 1);
    return seen.get(key);
  } };
}

function split(index, id) {
  const { stories, records } = globalThis.EditionCore.research.searchable(index);
  const files = {};
  const write = (name, n, width, lines) => {
    const file = `${name}-${String(n).padStart(width, "0")}.txt`;
    files[file] = `${file} ${id}\n${lines.join("")}end\n`;
  };

  // About the same size each. Returns the first key in each file.
  function lists(name, count, map) {
    const lines = [...map].map(([key, at]) => {
      const gaps = at.map((i, n) => (n ? i - at[n - 1] : i).toString(36));
      return [JSON.stringify(key).slice(1, -1), gaps.join(" ")];
    }).sort((a, b) => (a[0] < b[0] ? -1 : 1));
    const size = lines.reduce((sum, [key, at]) => sum + key.length + at.length + 2, 0) / count;
    const groups = [];
    let used = 0;
    for (const [key, at] of lines) {
      const n = Math.floor(used / size);
      if (!groups.length || n > groups[groups.length - 1].n) groups.push({ n, first: key, lines: [] });
      groups[groups.length - 1].lines.push(`${key}\t${at}\n`);
      used += key.length + at.length + 2;
    }
    groups.forEach((g, i) => write(name, i, 2, g.lines));
    return groups.map((g) => g.first);
  }

  function rows(name, size, items) {
    for (let i = 0; i * size < items.length; i++) {
      write(name, i, 3, items.slice(i * size, (i + 1) * size).map((x) => `${JSON.stringify(x)}\n`));
    }
  }

  // Stories
  const sources = table(), monitored = table(), editions = {}, dates = [];
  for (const [date, e] of Object.entries(index.editions || {})) {
    const ids = Object.fromEntries(Object.entries(e.sources).map(([id, s]) => [id, sources.number(s)]));
    editions[date] = { sources: monitored.number(ids), feeds_down: e.feeds_down, coverage_known: e.coverage_known };
  }
  for (const s of index.stories) {
    if (!dates.length || dates[dates.length - 1][0] !== s.date) dates.push([s.date, 0]);
    dates[dates.length - 1][1] += 1;
  }
  let storiesAFile = STORIES_A_FILE;
  const spread = (at) => new Set(at.map((i) => Math.floor(i / storiesAFile))).size;
  for (const at of stories.links().values()) while (spread(at) > STORY_FILES_A_LINK) storiesAFile *= 2;
  rows("stories", storiesAFile, index.stories.map((s) => ({
    date: s.date, day: s.day, headline: s.headline, bullets: s.bullets,
    articles: s.articles.map((a) => ({ source_id: a.source_id, title: a.title, url: a.url })),
    elsewhere: (s.elsewhere || []).map((a) => ({ source_id: a.source_id, title: a.title, url: a.url, sure: a.sure })),
  })));
  files["stories.json"] = JSON.stringify({
    note: NOTE, id, count: stories.count, a_file: storiesAFile, dates, editions, monitored: monitored.rows, sources: sources.rows,
    words: lists("story-words", STORY_WORD_FILES, stories.words()),
    links: lists("story-links", STORY_LINK_FILES, stories.links()),
  });

  // Records, newest first
  const recordSources = table(), kinds = table();
  const size = Math.max(RECORDS_A_FILE, Math.ceil(records.count / RECORD_FILES));
  rows("records", size, records.sorted.map((r) => ({ ...r, source: recordSources.number(r.source) })));
  const kind = records.sorted.map((r) => kinds.number({ date: r.date, source_id: r.source_id, role: r.role, outlets: r.outlets }));
  files["records.json"] = JSON.stringify({
    note: NOTE, id, count: records.count, a_file: size, sources: recordSources.rows, kinds: kinds.rows, kind,
    words: lists("record-words", RECORD_WORD_FILES, records.words()),
  });
  return files;
}

let input = "";
process.stdin.on("data", (chunk) => { input += chunk; });
process.stdin.on("end", () => { 
  const id = createHash("sha256").update(input).digest("hex").slice(0, 16);
  console.log(JSON.stringify(split(JSON.parse(input), id)));
});
