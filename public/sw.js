// Service worker: makes the atlas installable and usable offline after the first visit.
// Navigations: network first (fresh content), falling back to the cached shell.
// Static assets and 3D models: cache first (immutable, hashed or versioned files).
// The name comes from the model files and covers (scripts/asset-versions.mjs, before every build): with new ones, the old
// copies leave the device.
const CACHE = "anatomia-bb14dffa72";
const SCOPE = self.registration.scope;
const SHELL = [SCOPE, `${SCOPE}manifest.webmanifest`, `${SCOPE}icons/icon-192.png`, `${SCOPE}icons/icon-512.png`];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      // (other sites of the same domain keep theirs)
      .then((keys) => Promise.all(keys.filter((key) => key.startsWith("anatomia-") && key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

// What a page loaded before this worker took it over (ServiceWorkerRegistration.tsx): kept too, or the app would only open
// without a network from the second visit on.
self.addEventListener("message", (event) => {
  const urls = (event.data?.keep ?? []).filter((url) => url.startsWith(SCOPE));
  event.waitUntil(caches.open(CACHE).then((cache) => Promise.all(urls.map(async (url) => (await cache.match(url)) ?? cache.add(url).catch(() => undefined)))));
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET" || !request.url.startsWith(SCOPE)) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(SCOPE, copy));
          return response;
        })
        .catch(() => caches.match(SCOPE)),
    );
    return;
  }

  event.respondWith(
    caches.match(request).then(
      (cached) =>
        cached ??
        fetch(request).then((response) => {
          if (response.ok && response.type === "basic") {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        }),
    ),
  );
});
