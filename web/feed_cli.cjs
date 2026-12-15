// Builds RSS feeds with web/core.js for Python (standardedition/reader.py).
// Reads {"data": <page data>, "queries": ["topics=economy", ...]} on stdin and
// prints one feed per query as a JSON list. With "blindspots": true it adds the
// blind-spot feed, last.
require("./core.js");
let input = "";
process.stdin.on("data", (chunk) => { input += chunk; });
process.stdin.on("end", () => {
  const { data, queries, blindspots = false } = JSON.parse(input);
  const core = globalThis.EditionCore.create(data);
  const feeds = queries.map((q) => core.rss(core.fromQuery("?" + q), data.base_url));
  if (blindspots) feeds.push(core.blindspotRss(data.base_url));
  console.log(JSON.stringify(feeds));
});
