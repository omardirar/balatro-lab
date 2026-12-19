const CACHE = "balatro-lab-shell-v1";
const ASSETS = new Map([
  ["/lab/", "text/html"],
  ["/lab/app.js", "javascript"],
  ["/lab/style.css", "text/css"],
  ["/lab/manifest.webmanifest", "manifest"],
  ["/lab/icon-180.png", "image/png"],
  ["/lab/icon-192.png", "image/png"],
  ["/lab/icon-512.png", "image/png"],
]);

function staticResponse(response, mime) {
  return response.ok && !response.redirected && response.headers.get("content-type")?.includes(mime);
}

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await Promise.allSettled([...ASSETS].map(async ([path, mime]) => {
      const response = await fetch(path, { cache: "reload" });
      if (staticResponse(response, mime)) await cache.put(path, response);
    }));
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (key.startsWith("balatro-lab-shell-") && key !== CACHE) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  const mime = ASSETS.get(url.pathname);
  if (event.request.method !== "GET" || url.origin !== location.origin || url.search || !mime) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    let response;
    try {
      response = await fetch(event.request);
    } catch (error) {
      const saved = await cache.match(event.request);
      if (saved) return saved;
      throw error;
    }
    if (staticResponse(response, mime)) {
      try { await cache.put(event.request, response.clone()); } catch {}
    }
    return response;
  })());
});
