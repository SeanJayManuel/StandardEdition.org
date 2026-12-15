// The service worker: keeps a copy of the last edition this browser loaded, so
// it still opens without a connection.
//
// Everything is network first. The saved copy is used only when a request
// fails, so a reader who is online never gets an old edition from here. Any
// address not named below goes straight to the network, as if this file didn't
// exist: feeds, /mcp, /api/, /archive/ and the data files are never touched.
//
// standardedition/render.py fills in VERSION and FILES. VERSION is a
// fingerprint of this file and FILES, so it changes when they do and not with
// each edition. To withdraw the worker, see docs/launch-checklist.md.
"use strict";

const PREFIX = "standard-edition-";
const VERSION = "__VERSION__";
const CACHE = PREFIX + VERSION;
const FILES = ["__FILES__"];  // the offline page, the fonts and the tab icon
const HOME = "/";
const OFFLINE = "/offline/";
const UNTOUCHED = /^\/(?:api|archive|feeds|mcp)\//;

self.addEventListener("install", (event) => {
  // The first visit loads before the worker exists, so the edition is fetched here too.
  // If any of this fails, the install fails and the previous worker stays.
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await cache.addAll(FILES.map((path) => new Request(path, { cache: "no-cache" })));
    await saveEdition(await fetch(HOME, { cache: "no-cache" }));
    if (!await cache.match(HOME)) await keepEarlierEdition(cache);
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter((n) => n.startsWith(PREFIX) && n !== CACHE).map((n) => caches.delete(n)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const request = event.request, url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (request.mode === "navigate") {
    if (url.pathname === HOME) event.respondWith(home(event));
    else if (url.pathname.endsWith("/") && !UNTOUCHED.test(url.pathname)) event.respondWith(otherPage(request));
  } else if (FILES.includes(url.pathname)) {
    event.respondWith(fetch(request).catch(() => saved(url.pathname)));
  }
});

async function home(event) {
  let response;
  try {
    // "no-cache" checks with the server even when the browser holds a recent
    // copy, so a page that loads here really came from the site just now.
    response = await fetch(event.request, { cache: "no-cache" });
  } catch (e) {
    return saved(HOME, OFFLINE);
  }
  event.waitUntil(saveEdition(response.clone()).catch(() => {}));  // a full disk mustn't matter to the reader
  return response;
}

// Pages that aren't saved, like past editions, say so instead of failing.
function otherPage(request) {
  return fetch(request).catch(() => saved(OFFLINE));
}

// Settings in the address never reach the saved copy: it's always stored as "/".
// It's marked as a copy here, which is how web/app.js knows to say so.
async function saveEdition(response) {
  if (!response.ok || response.redirected) return;
  const page = await response.text();
  if (!page.includes("window.STANDARD_EDITION")) return;
  const copy = new Response(page.replace("<html", "<html data-saved-copy"),
    { headers: { "content-type": "text/html; charset=utf-8" } });
  await (await caches.open(CACHE)).put(HOME, copy);
}

// The site answered with an error while this worker was installing. The old worker's
// copies are about to go, so the edition it saved moves here.
async function keepEarlierEdition(cache) {
  for (const name of await caches.keys()) {
    const edition = name.startsWith(PREFIX) && name !== CACHE && await (await caches.open(name)).match(HOME);
    if (edition) return cache.put(HOME, edition);
  }
}

async function saved(...paths) {
  try {
    const cache = await caches.open(CACHE);
    for (const path of paths) {
      const match = await cache.match(path, { ignoreVary: true });
      if (match) return match;
    }
  } catch (e) { /* storage unavailable */ }
  return Response.error();
}
