// Times one MCP tool call for scripts/measure_search.py, the first in a new
// process. Files are read from disk beforehand, so only the function's work counts.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const [fn, site, call] = process.argv.slice(2);
const files = new Map();
for (const name of readdirSync(site, { recursive: true })) {
  if (statSync(join(site, name)).isFile()) files.set(`/${name.replaceAll("\\", "/")}`, readFileSync(join(site, name)));
}
const read = [];
const env = { ASSETS: { fetch: async (url) => {
  const file = files.get(new URL(url).pathname);
  read.push(file ? file.length : 0);
  return new Response(file, { status: file ? 200 : 404 });
} } };
const { onRequest } = await import(pathToFileURL(fn).href);

async function time(params) {
  const request = new Request("https://example.org/mcp", {
    method: "POST", body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params }) });
  const cpu = process.cpuUsage(), start = performance.now();
  const text = await (await onRequest({ request, env })).text();
  const ms = performance.now() - start, used = process.cpuUsage(cpu);
  if (JSON.parse(text).result.isError) throw new Error(text);
  return { ms, cpu: (used.user + used.system) / 1000, bytes: text.length };
}

// What any first call costs in node, with no data to read. Cloudflare has its own version of this.
await time({ name: "get_edition", arguments: {} }).catch(() => {});
read.length = 0;
const first = await time(JSON.parse(call));
const reads = read.length, loaded = read.reduce((a, b) => a + b, 0);
const second = await time(JSON.parse(call));
console.log(JSON.stringify({ first: first.ms, cpu: first.cpu, second: second.ms, reads, loaded, answer: first.bytes }));
