// Compares functions/mcp.js with a plain reference: the searches as they were
// written before the index was split, reading all of research.json and checking
// every story and record. It's here only to be compared with, and is kept simple
// rather than fast. If a matching rule changes on purpose, change it here too.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const [fn, site] = process.argv.slice(2);
const calls = JSON.parse(readFileSync(0, "utf8"));
const { onRequest } = await import(pathToFileURL(fn).href);
const Core = globalThis.EditionCore;
const json = (name) => JSON.parse(readFileSync(join(site, "api/v1", name), "utf8"));
const index = json("research.json"), sources = json("sources.json");
const { tokens } = Core.research;

function urlWords(q) {
  try {
    return new URL(q).pathname.split(/[\/_\-.]+/)
      .filter((w) => /[a-z]/i.test(w) && !/^(index|html?|php|amp|article|story|news)$/i.test(w)).join(" ");
  } catch (e) { return q; }
}

function lookup(query, limit) {
  let q = query.trim();
  if (!q) return { matches: [], how: "empty" };
  if (/^https?:\/\//i.test(q)) {
    const exact = index.stories.filter((s) => s.articles.some((a) => a.url.replace(/\/$/, "") === q.replace(/\/$/, "")));
    if (exact.length) return { matches: exact.map((story) => ({ story, strength: 1 })), how: "link" };
    q = urlWords(q);
  }
  const words = [...new Set(tokens(q))];
  if (!words.length) return { matches: [], how: "words" };
  const docs = index.stories.map((s) => new Set(tokens([s.headline, ...s.bullets, ...s.articles.map((a) => a.title)].join(" "))));
  const weight = words.map((w) => Math.log((docs.length + 1) / (docs.filter((d) => d.has(w)).length + 0.5)));
  const total = weight.reduce((a, b) => a + b, 0) || 1;
  // This sort leaves same-day ties to node, which puts the later story first. web/core.js now says so outright.
  return { how: "words", matches: index.stories.map((story, i) => ({
    story, strength: Math.round((words.reduce((sum, w, n) => sum + (docs[i].has(w) ? weight[n] : 0), 0) / total) * 100) / 100,
  })).filter((m) => m.strength >= 0.4)
    .sort((a, b) => b.strength - a.strength || (a.story.date < b.story.date ? 1 : -1)).slice(0, limit) };
}

function coverage({ query, limit = 5 }) {
  const found = lookup(query, limit);
  return { how: found.how, matches: found.matches.map(({ story, strength }) => {
    const context = Core.research.coverageContext(index, story, sources.sources);
    const core = Core.create({ ...sources, sources: context.sources });
    const sc = core.score(story.articles.map((a) => a.source_id));
    const names = (ids, map) => ids.map((id) => map[id].name).sort();
    const report = (a) => {
      const s = context.sources[a.source_id] || {};
      return { source_id: a.source_id, outlet: s.name || a.source_id, lean: s.lean, type: s.type, title: a.title, url: a.url };
    };
    return {
      date: story.date, day: story.day, headline: story.headline, bullets: story.bullets, strength,
      match: strength >= 0.75 ? "close" : "possible",
      score: { total: sc.total, outlets: sc.outlets, leans: sc.leans, has_record: sc.hasRecord }, why: core.explain(sc),
      covered_by: story.articles.map(report),
      separate_reports: (story.elsewhere || []).map((a) => ({ ...report(a), same_news: a.sure })),
      did_not_run: names(context.not_observed, context.sources), not_observed: names(context.not_observed, context.sources),
      unavailable: names(context.unavailable, context.sources), not_monitored: names(context.not_monitored, sources.sources),
      coverage_known: context.known,
    };
  }) };
}

function records({ q = "", source, role, uncovered, from, to, limit = 20 }) {
  const words = tokens(q);
  const found = q.trim() && !words.length ? [] : index.records.filter((r) => {
    const have = tokens(`${r.title} ${r.summary} ${r.story_headline}`);
    return (!source || r.source_id === source) && (!role || r.role === role) && !(uncovered && r.outlets > 0) &&
      !(from && r.date < from) && !(to && r.date > to) && words.every((w) => have.includes(w));
  }).sort((a, b) => (a.published_at < b.published_at ? 1 : a.published_at > b.published_at ? -1 : 0));
  return { total: found.length, returned: Math.min(found.length, limit), records: found.slice(0, limit) };
}

let read = [];
const env = { ASSETS: { fetch: async (url) => {
  const path = new URL(url).pathname, file = join(site, path);
  read.push(path);
  return existsSync(file) ? new Response(readFileSync(file)) : new Response("", { status: 404 });
} } };

// What's only in the wording around a search. Everything else must match, key order included.
function bare(answer) {
  const { last_days, note, ...rest } = answer;
  rest.matches?.forEach((m) => { delete m.coverage_note; });
  return JSON.stringify(rest);
}

const out = { different: [], found: {}, reads: 0, paths: [] };
for (const [name, args] of calls) {
  read = [];
  // A new address gives the function's module a new cache, as a fresh copy on Cloudflare would have.
  const fresh = calls.length < 50 ? (await import(`${pathToFileURL(fn).href}?${out.paths.length}-${Math.random()}`)).onRequest : onRequest;
  const response = await fresh({ env, request: new Request("https://example.org/mcp", { method: "POST",
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name, arguments: args } }) }) });
  const { result } = await response.json();
  const want = JSON.stringify(name === "search_coverage" ? coverage(args) : records(args));
  if (result.isError || bare(result.structuredContent) !== want) out.different.push([name, args]);
  const how = name === "search_records" ? "records" : result.structuredContent.how;
  const some = (result.structuredContent.matches || result.structuredContent.records || []).length ? "some" : "none";
  out.found[`${how} ${some}`] = (out.found[`${how} ${some}`] || 0) + 1;
  out.reads = Math.max(out.reads, read.length);
  if (new Set(read).size !== read.length) out.different.push(["read a file twice", name, args]);
  out.paths.push(...read);
}
out.paths = [...new Set(out.paths)].sort();
console.log(JSON.stringify(out));
