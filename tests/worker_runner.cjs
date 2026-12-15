// Runs an exported sw.js outside a browser, with stand-ins for its caches and
// the network, and prints what it did. Steps come from tests/test_installable.py:
//   node tests/worker_runner.cjs <sw.js> '<json steps>'
const fs = require("fs");
const vm = require("vm");
const ORIGIN = "https://news.example";
const steps = JSON.parse(process.argv[3]);
const stores = new Map(), handlers = {}, calls = { skipped: 0, claimed: 0, unregistered: 0 };
const address = (x) => new URL(typeof x === "string" ? x : x.url, ORIGIN).href;
let network = {}, asked = [];

class PageRequest extends Request { constructor(url, init) { super(address(url), init); } }
async function fetchStandIn(request, init) {
  const path = address(request).slice(ORIGIN.length);
  asked.push([path, (init && init.cache) || request.cache || "default"]);
  const answer = network[path] || network["*"];
  if (!answer) throw new TypeError("offline");
  if (answer.slow) await new Promise((r) => setTimeout(r, 30));  // longer than any timer below
  if (init && init.signal && init.signal.aborted) throw new TypeError("timed out");
  const response = new Response(answer.body, { status: answer.status || 200, headers: { "content-type": "text/html" } });
  // A real clone keeps this, but one made from a stand-in has to be told.
  const mark = (r) => {
    if (answer.redirected) Object.defineProperty(r, "redirected", { value: true });
    const clone = r.clone.bind(r);
    r.clone = () => mark(clone());
    return r;
  };
  return mark(response);
}
const caches = {
  async open(name) {
    if (!stores.has(name)) stores.set(name, new Map());
    const store = stores.get(name);
    return {
      async put(key, response) { store.set(address(key), await response.text()); },
      async match(key) { const body = store.get(address(key)); return body === undefined ? undefined : new Response(body); },
      async addAll(requests) {
        for (const r of requests) {
          const response = await fetchStandIn(r);
          if (!response.ok) throw new TypeError("bad response");
          store.set(address(r), await response.text());
        }
      },
    };
  },
  async keys() { return [...stores.keys()]; },
  async delete(name) { return stores.delete(name); },
};
const self = {
  location: new URL(ORIGIN + "/sw.js"),
  addEventListener: (type, handler) => { handlers[type] = handler; },
  skipWaiting: async () => { calls.skipped += 1; },
  clients: { claim: async () => { calls.claimed += 1; } },
  registration: { unregister: async () => { calls.unregistered += 1; } },
};
const start = (code) => vm.runInNewContext(code,
  { self, caches, fetch: fetchStandIn, Request: PageRequest, Response, URL, Promise, AbortController,
    // Timers run out at once, so a time limit on a slow request would show.
    setTimeout: (f) => setTimeout(f, 0), clearTimeout, AbortSignal: { timeout: () => AbortSignal.abort() } });

start(fs.readFileSync(process.argv[2], "utf8"));

async function send(type, event) {
  const waits = [];
  let answer = null;
  if (handlers[type]) handlers[type]({ ...event, waitUntil: (p) => waits.push(p), respondWith: (p) => { answer = p; } });
  const response = answer && await answer;
  await Promise.all(waits);
  return response;
}

async function main() {
  const out = [];
  for (const step of steps) {
    asked = [];
    if (step.network) network = step.network;
    if (step.script) start(step.script);  // the next worker, over the same caches
    const row = {};
    if (step.cache) for (const name of step.cache) await caches.open(name);
    if (step.send) {
      try { await send(step.send, {}); } catch (e) { row.failed = String(e.message); }
    }
    if (step.get) {
      const response = await send("fetch", { request: {
        url: address(step.get), method: step.method || "GET", mode: step.mode || "navigate", cache: "default" } });
      row.handled = response !== null;
      if (response) Object.assign(row, { type: response.type, status: response.status, body: response.type === "error" ? null : await response.text() });
    }
    out.push({ ...row, asked, caches: [...stores.keys()], ...calls });
  }
  console.log(JSON.stringify({ steps: out, handlers: Object.keys(handlers),
    stored: Object.fromEntries([...stores].map(([name, store]) => [name, [...store.keys()].map((k) => k.slice(ORIGIN.length))])) }));
}
main();
