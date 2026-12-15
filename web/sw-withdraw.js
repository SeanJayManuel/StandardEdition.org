// Published as /sw.js in place of web/sw.js when config.OFFLINE_COPY is False.
// It removes the worker and its saved copies from every browser that has them,
// and touches nothing else. Deleting /sw.js instead would not work: browsers
// keep the worker they have when the file is missing.
"use strict";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter((n) => n.startsWith("standard-edition-")).map((n) => caches.delete(n)));
    await self.registration.unregister();
  })());
});
