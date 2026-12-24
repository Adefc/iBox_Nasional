const CACHE_NAME = "ibox-assets-v1";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (event) => {
  const url = event.request.url || "";
  if (event.request.method === "GET" && url.includes("/data/") && url.endsWith(".json")) {
    event.respondWith(caches.open(CACHE_NAME).then((cache) => cache.match(event.request).then((cached) => {
      const netFetch = fetch(event.request).then((resp) => { if (resp && resp.ok) cache.put(event.request, resp.clone()); return resp; }).catch(() => cached);
      return cached || netFetch;
    })));
  }
});
self.addEventListener("push", (event) => {
  const data = event.data ? event.data.json() : {};
  event.waitUntil(self.registration.showNotification(data.title || "iBox Analytics", { body: data.body || "Ada update data terbaru di dashboard.", icon: "icon-192.png", data: { url: data.url || "./" } }));
});
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(clients.openWindow((event.notification.data && event.notification.data.url) || "./"));
});
