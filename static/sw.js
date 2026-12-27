const CACHE_NAME = "rom-ortho-inc1-v23";
const CORE_ASSETS = [
  "/",
  "/static/css/styles.css?v=23",
  "/static/js/app.js?v=23",
  "/static/js/learning.js?v=23",
  "/static/js/analytics_r4.js?v=23",
  "/static/js/ecosystem_r5.js?v=23",
  "/static/js/specialized_r7.js?v=23"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(CORE_ASSETS).catch(() => {}))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.pathname.startsWith("/.well-known/")) return;

  // Cache-first for images (Supabase Storage / radiographs) & static assets
  if (req.destination === "image" || url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        return fetch(req).then((res) => {
          if (res && res.status === 200) {
            const copy = res.clone();
            caches.open(CACHE_NAME).then((c) => c.put(req, copy));
          }
          return res;
        }).catch(() => cached);
      })
    );
    return;
  }

  // Network-first with offline cache fallback for MCQs, exams, specialized modules & SPA shell
  if (
    url.pathname === "/" ||
    url.pathname.startsWith("/api/mcqs") ||
    url.pathname.startsWith("/api/categories") ||
    url.pathname.startsWith("/api/r7/modules") ||
    url.pathname.startsWith("/api/r5/faculty-exams")
  ) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res && res.status === 200) {
            const copy = res.clone();
            caches.open(CACHE_NAME).then((c) => c.put(req, copy));
          }
          return res;
        })
        .catch(() => caches.match(req))
    );
  }
});
