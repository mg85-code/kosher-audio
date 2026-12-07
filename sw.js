"use strict";
/* Jewdio service worker: app shell cache + offline downloads.
   Versioned shell cache; the downloads cache (ka-downloads-v1) is owned by
   the page and is never deleted here. */
const SHELL = "ka-shell-v33";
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
        .then(function (hit) { return hit || fetch(req); })
    );
  }
});
