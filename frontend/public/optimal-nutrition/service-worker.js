const CACHE_NAME = "optimal-nutrition-page-v13";
const LEGACY_CACHE_PREFIX = "optimal-nutrition-shell-";
const OWN_CACHE_PREFIX = "optimal-nutrition-page-";
const BASE_URL = new URL("./", self.location.href);
const APP_FILES = [
  "./",
  "./index.html",
  "./manifest.webmanifest",
  "./content/content.json",
  "./icons/icon.svg",
  "./icons/icon-192.png",
  "./icons/icon-512.png",
  "./apple-touch-icon.png"
].map((path) => new URL(path, BASE_URL).href);

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(APP_FILES))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys
        .filter((key) => key.startsWith(LEGACY_CACHE_PREFIX)
          || (key.startsWith(OWN_CACHE_PREFIX) && key !== CACHE_NAME))
        .map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;

  const isNavigation = request.mode === "navigate";
  const isContent = url.pathname.includes("/content/") && url.pathname.endsWith(".json");

  if (isNavigation || isContent) {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.put(request, copy)));
          }
          return response;
        })
        .catch(async () => {
          const cached = await caches.match(request);
          if (cached) return cached;
          if (isNavigation) return caches.match(new URL("./index.html", BASE_URL));
          return Response.error();
        })
    );
    return;
  }

  event.respondWith(
    caches.match(request).then((cached) => cached || fetch(request).then((response) => {
      if (response.ok) {
        const copy = response.clone();
        event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.put(request, copy)));
      }
      return response;
    }))
  );
});
