{% autoescape off %}// Latitude Ops service worker: caches static files only. Pages, HTMX requests and saves always
// go to the server (no offline data entry). A rebuilt static file changes its URL and the cache name.
const CACHE = "{{ cache }}";
const STATIC_PREFIX = {{ static_prefix }};
const PRECACHE = {{ urls }};

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin || !url.pathname.startsWith(STATIC_PREFIX)) {
    return;  // not a static file: let the browser go to the server as usual
  }
  event.respondWith(
    caches.open(CACHE).then((cache) =>
      cache.match(event.request).then((hit) =>
        hit || fetch(event.request).then((response) => {
          if (response.ok) { cache.put(event.request, response.clone()); }
          return response;
        })
      )
    )
  );
});
{% endautoescape %}
