const CACHE_NAME = "rom-ortho-v26";
self.addEventListener("install", (e) => { self.skipWaiting(); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.map((k) => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname === "/" || url.pathname.startsWith("/.well-known/")) return;
  if (e.request.destination === "image" || url.pathname.startsWith("/api/r7/modules")) {
    e.respondWith(
      fetch(e.request).then((res) => {
        if (res && res.status === 200) {
          const c = res.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(e.request, c));
        }
        return res;
      }).catch(() => caches.match(e.request))
    );
  }
});
