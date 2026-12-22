#!/usr/bin/env python3
"""Build the full-archive episode search index for Jewdio.

Reads episodes.json and archives/<show>.json and writes search/:
  meta.json            build id, show ids, block size, which word prefixes are split
  t/<n>.json           episode blocks: [showIndex, title, date, duration, idSuffix]
  w/<prefix>.json      word -> episode numbers (newest first), delta + base36 encoded

Episode numbers count from the oldest episode (0) to the newest, so each day's
build only adds to the end and old files stay the same (small daily commits).
Show numbers are kept from the previous build for the same reason. Only titles are indexed (descriptions
would make the index several times bigger). Hosted free on GitHub Pages next
to the archives. Run after every catalog update:  python3 tools/build_search.py
"""
import json, os, re, shutil, sys, time, unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "search")
BLOCK = 500
SPLIT_AT = 120_000  # bytes; bigger 2-letter shards are split into 3-letter ones
# Words so common that they find nothing useful (the app ignores them too).
STOP = set("""a an and the of in on to for with by from at is are be as or ep episode part pt
shiur shiurim rabbi rav r reb harav hagaon""".split())

WORD = re.compile(r"[^\W_]+", re.UNICODE)


def words(text):
    t = unicodedata.normalize("NFKD", str(text or "")).lower()
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub("['\u2019\u05f3\u05f4\"]", "", t)
    return WORD.findall(t)


def b36(n):
    s = ""
    while True:
        n, r = divmod(n, 36)
        s = "0123456789abcdefghijklmnopqrstuvwxyz"[r] + s
        if not n:
            return s


def enc(ids):
    out, prev = [], -1
    for i in ids:
        out.append(b36(i - prev - 1))
        prev = i
    return ",".join(out)


def main():
    cat = json.load(open(os.path.join(ROOT, "episodes.json")))
    shows = cat["shows"]
    old = []
    try:
        old = json.load(open(os.path.join(OUT, "meta.json"))).get("shows") or []
    except Exception:
        pass
    show_ids = list(old) + [s["id"] for s in shows if s["id"] not in set(old)]
    sidx = {sid: i for i, sid in enumerate(show_ids)}
    eps = {}
    for s in shows:
        for e in s.get("episodes") or []:
            eps[e["id"]] = (sidx[s["id"]], e)
        path = os.path.join(ROOT, "archives", s["id"] + ".json")
        if os.path.exists(path):
            try:
                items = json.load(open(path))
            except Exception:
                items = []
            for e in items if isinstance(items, list) else []:
                if isinstance(e, dict) and str(e.get("id", "")).startswith(s["id"] + ":") and e.get("audio"):
                    eps.setdefault(e["id"], (sidx[s["id"]], e))
    order = sorted(eps.values(), key=lambda x: (x[1].get("date") or "", x[1]["id"]))

    tmp = OUT + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(os.path.join(tmp, "t"))
    os.makedirs(os.path.join(tmp, "w"))

    post = {}
    for n, (si, e) in enumerate(order):
        for w in set(words(e.get("title"))):
            if len(w) < 2 or w in STOP:
                continue
            post.setdefault(w, []).append(n)
    for b in range(0, len(order), BLOCK):
        rows = [[si, e.get("title") or "", e.get("date") or "", int(e.get("duration") or 0), e["id"].split(":", 1)[1]]
                for si, e in order[b:b + BLOCK]]
        with open(os.path.join(tmp, "t", f"{b // BLOCK}.json"), "w") as f:
            json.dump(rows, f, ensure_ascii=False, separators=(",", ":"))

    shards = {}
    for w, ids in post.items():
        shards.setdefault(w[:2], {})[w] = enc(ids)
    split = []
    for p2, d in list(shards.items()):
        size = len(json.dumps(d, ensure_ascii=False))
        if size > SPLIT_AT:
            split.append(p2)
            del shards[p2]
            for w, v in d.items():
                shards.setdefault("3_" + w[:3], {})[w] = v
    for key, d in shards.items():
        name = key[2:] if key.startswith("3_") else key
        with open(os.path.join(tmp, "w", name + ".json"), "w") as f:
            json.dump(d, f, ensure_ascii=False, separators=(",", ":"))

    meta = {"v": time.strftime("%Y%m%d%H%M"), "n": len(order), "block": BLOCK,
            "shows": show_ids, "split": sorted(split), "stop": sorted(STOP)}
    with open(os.path.join(tmp, "meta.json"), "w") as f:
        json.dump(meta, f, ensure_ascii=False, separators=(",", ":"))
    shutil.rmtree(OUT, ignore_errors=True)
    os.rename(tmp, OUT)
    total = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(OUT) for f in fs)
    print(f"search index: {len(order):,} episodes, {len(post):,} words, "
          f"{len(shards)} word files ({len(split)} split), {total / 1e6:.1f} MB")


if __name__ == "__main__":
    sys.exit(main())
