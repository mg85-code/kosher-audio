"use strict";
/* Jewdio service worker: app shell cache + offline downloads.
   Versioned shell cache; the downloads cache (ka-downloads-v1) is owned by
   the page and is never deleted here. */
const SHELL = "ka-shell-v332";
const DL = "ka-downloads-v1";
const DATA = "ka-data-v1";
let trimming = false;
async function trimData(cache) {
  if (trimming) return; trimming = true;
  try { const keys = await cache.keys(); for (let i = 0; i < keys.length - 400; i++) await cache.delete(keys[i]); } catch (err) {}
  trimming = false;
}
const CORE = ["./", "./index.html", "./manifest.webmanifest", "./icon.svg", "./wordmark-dark.png", "./wordmark-light.png"];

self.addEventListener("install", function (e) { self.skipWaiting();
  e.waitUntil(
    caches.open(SHELL).then(function (c) { return c.addAll(CORE.map(function (path) { return new Request(path, {cache: "reload"}); })); })
  );
});

self.addEventListener("activate", function (e) {
  e.waitUntil(
    caches.keys().then(async function (keys) {
      const old = keys.filter(function (k) { return k.startsWith("ka-shell-") && k !== SHELL; });
      try {
        const catalog = new URL("episodes.json", self.registration.scope).href;
        const nc = await caches.open(SHELL);
        if (!(await nc.match(catalog))) {
          for (const k of old) {
            const hit = await (await caches.open(k)).match(catalog);
            if (hit) { await nc.put(catalog, hit); break; }
          }
        }
      } catch (err) {}
      return Promise.all(old.map(function (k) { return caches.delete(k); }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("message", function (e) {
  if (e.data === "SKIP_WAITING") self.skipWaiting();
});

self.addEventListener("fetch", function (e) {
  const req = e.request;
  if (req.method !== "GET") return;
  let url;
  try { url = new URL(req.url); } catch (err) { return; }

  const root = new URL(self.registration.scope);
  const shell = new URL("index.html", root);
  const catalog = new URL("episodes.json", root);
  // Only control the Jewdio entry, not the legacy downloader below it.
  const nav = req.mode === "navigate" && url.origin === root.origin &&
    (url.pathname === root.pathname || url.pathname === shell.pathname);
  const data = url.origin === root.origin && url.pathname === catalog.pathname;
  if (nav || data) {
    const key = nav ? shell.href : catalog.href;
    e.respondWith((async function () {
      let cache;
      try { cache = await caches.open(SHELL); } catch (err) {}
      // The app page itself: get the newest version first (so updates show on the next open),
      // but never wait more than 2.5 seconds; then use the saved copy.
      if (nav) {
        try {
          const r = await Promise.race([
            fetch(req, {cache: "no-cache"}),
            new Promise(function (_, rej) { setTimeout(function () { rej(new Error("slow")); }, 2500); })
          ]);
          if (r && r.ok) { if (cache) { try { await cache.put(key, r.clone()); } catch (err) {} } return r; }
        } catch (err) {}
      }
      if (cache) {
        const hit = await cache.match(key);
        if (hit) {
          fetch(req, {cache: "no-cache"}).then(async function (r) {
            if (r.ok) { try { await cache.put(key, r.clone()); } catch (err) {} }
          }).catch(function () {});
          return hit;
        }
      }
      let response;
      try {
        response = await fetch(req, {cache: "no-cache"});
        if (response.ok) {
          if (cache) { try { await cache.put(key, response.clone()); } catch (err) {} }
          return response;
        }
      } catch (err) {}
      return (cache && await cache.match(key)) || response || Response.error();
    })());
    return;
  }

  // Podcast archives and the search index (GitHub Pages): show the saved copy at once,
  // refresh it in the background. Kept to the newest 400 files.
  if (url.hostname === "mg85-code.github.io" && /\/kosher-audio\/(archives|search)\//.test(url.pathname)) {
    e.respondWith((async function () {
      // Search files carry their index version (?v=), so a saved copy is exact: use it.
      // meta.json says which version is current: always ask the network first.
      // Archives: saved copy at once, fresh copy fetched for next time.
      const isMeta = /\/search\/meta\.json$/.test(url.pathname);
      const isSearch = /\/search\//.test(url.pathname);
      const key = isSearch ? req.url : url.origin + url.pathname;
      let cache; try { cache = await caches.open(DATA); } catch (err) {}
      if (isMeta) {
        try { const r = await fetch(req); if (r.ok && cache) { try { await cache.put(url.origin + url.pathname, r.clone()); } catch (err) {} } return r; }
        catch (err) { const old = cache && await cache.match(url.origin + url.pathname); return old || Response.error(); }
      }
      const hit = cache && await cache.match(key);
      if (hit && isSearch) return hit;
      const net = fetch(req).then(async function (r) {
        if (r.ok && cache) { try { await cache.put(key, r.clone()); trimData(cache); } catch (err) {} }
        return r;
      });
      if (hit) { net.catch(function () {}); return hit; }
      try { return await net; } catch (err) { return Response.error(); }
    })());
    return;
  }
  if (req.destination === "audio" || /\.(mp3|m4a|aac|ogg|oga|wav|opus)(\?|$)/i.test(url.pathname)) {
    e.respondWith(
      caches.open(DL).then(function (c) { return c.match(req, { ignoreSearch: true }); })
        .then(function (hit) {
          if (!hit) return fetch(req);
          const rg = req.headers.get("range");
          if (!rg || hit.type === "opaque") return hit;
          const m = /bytes=(\d*)-(\d*)/.exec(rg);
          if (!m) return hit;
          return hit.blob().then(function (b) {
            const size = b.size;
            let start = m[1] === "" ? Math.max(0, size - parseInt(m[2], 10)) : parseInt(m[1], 10);
            let end = m[1] === "" || m[2] === "" ? size - 1 : Math.min(parseInt(m[2], 10), size - 1);
            if (start >= size) return new Response("", { status: 416, headers: { "Content-Range": "bytes */" + size } });
            return new Response(b.slice(start, end + 1), { status: 206, headers: {
              "Content-Type": hit.headers.get("Content-Type") || b.type || "audio/mpeg",
              "Content-Range": "bytes " + start + "-" + end + "/" + size,
              "Content-Length": String(end - start + 1), "Accept-Ranges": "bytes" } });
          });
        })
    );
  }
});

// New-episode alerts (sent by tools/send_alerts.mjs through Firebase Cloud Messaging).
self.addEventListener("push", function (e) {
  let j = {};
  try { j = e.data ? e.data.json() : {}; } catch (err) {}
  const d = j.data || j.notification || {};
  const title = String(d.title || "Jewdio").slice(0, 80);
  e.waitUntil(self.registration.showNotification(title, {
    body: String(d.body || "New episodes from podcasts you follow").slice(0, 200),
    icon: "icons/icon-192.png", badge: "icons/icon-maskable-192.png",
    tag: "jewdio-new", renotify: false,
    data: { url: d.url || "./#/new" }
  }));
});

self.addEventListener("notificationclick", function (e) {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || "./#/new", self.registration.scope).href;
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (list) {
    for (const c of list) { if (c.url.startsWith(self.registration.scope) && "focus" in c) { c.navigate(url).catch(function () {}); return c.focus(); } }
    return self.clients.openWindow(url);
  }));
});
