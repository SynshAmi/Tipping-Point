const CACHE_NAME = "tippingpoint-pyodide-v1";
const PYODIDE_PREFIX = "https://cdn.jsdelivr.net/pyodide/";

function shouldCache(url) {
  return (
    url.startsWith(PYODIDE_PREFIX) ||
    url.startsWith(self.location.origin + "/wheels/")
  );
}

self.addEventListener("install", (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET" || !shouldCache(event.request.url)) return;
  event.respondWith(
    caches.open(CACHE_NAME).then(async (cache) => {
      const hit = await cache.match(event.request);
      if (hit) return hit;
      const res = await fetch(event.request);
      if (res.ok) cache.put(event.request, res.clone());
      return res;
    }),
  );
});
