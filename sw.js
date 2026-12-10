"use strict";
/* Jewdio service worker: app shell cache + offline downloads.
   Versioned shell cache; the downloads cache (ka-downloads-v1) is owned by
   the page and is never deleted here. */
const SHELL = "ka-shell-v43";
const DL = "ka-downloads-v1";
const CORE = ["./", "./index.html", "./episodes.json", "./manifest.webmanifest", "./icon.svg", "./wordmark-dark.png", "./wordmark-light.png"];

self.addEventListener("install", function (e) {
  e.waitUntil(
    caches.open(SHELL).then(function (c) { return c.addAll(CORE); }).catch(function () {})
  );
});

self.addEventListener("activate", function (e) {
  e.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (k) { return k !== SHELL && k !== DL; })
        .map(function (k) { return caches.delete(k); }));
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

  if (req.mode === "navigate") {
    e.respondWith(
      fetch(req).then(function (r) {
        const cp = r.clone();
        caches.open(SHELL).then(function (c) { c.put("./index.html", cp); }).catch(function () {});
        return r;
      }).catch(function () { return caches.match("./index.html"); })
    );
    return;
  }

  if (url.pathname.endsWith("episodes.json")) {
    e.respondWith(
      caches.open(SHELL).then(function (c) {
        return c.match(req).then(function (hit) {
          const net = fetch(req).then(function (r) {
            if (r.ok) c.put(req, r.clone());
            return r;
          }).catch(function () { return hit; });
          return hit || net;
        });
      })
    );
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
