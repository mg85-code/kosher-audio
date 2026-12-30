#!/usr/bin/env python3
"""World popularity for each podcast, from Apple Podcasts rating counts.

Runs daily on GitHub; each podcast is re-measured about once a week.
1. Find the podcast on Apple (iTunes Search API), matched by feed address,
   or by exact title and author when the feed address differs.
2. Read the number of ratings from its public Apple Podcasts page.

Writes popularity.json (details, kept between runs) and pop.json
({podcast_id: ratings}, read by the app). Apple's search allows about 20
requests a minute, so each run does a limited batch and continues next day.
Nothing here signs in or uses a key; it only reads public pages.
"""
import json, os, re, sys, time, urllib.parse, urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DETAILS = ROOT / "popularity.json"
OUT = ROOT / "pop.json"
REPORT = ROOT / "reports" / "popularity.md"
PINNED = ["kiddush-club-news-for-jews"]  # owner pins, first = top
UA = {"User-Agent": "Mozilla/5.0 (compatible; JewdioBot/1.0; +https://kosher-audio.web.app)"}
SEARCH_BUDGET = int(os.environ.get("SEARCH_BUDGET", "800"))   # Apple searches per run
PAGE_BUDGET = int(os.environ.get("PAGE_BUDGET", "1500"))      # Apple pages per run
ONLY = int(os.environ.get("ONLY", "0"))                       # test runs: first N podcasts only
REFRESH_DAYS = 7
RETRY_MISSING_DAYS = 30


def get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def norm_feed(u):
    u = (u or "").strip().lower()
    u = re.sub(r"^https?://", "", u)
    u = re.sub(r"^www\.", "", u)
    return u.split("?")[0].rstrip("/")


def norm_text(t):
    return re.sub(r"[^\w]+", " ", (t or "").lower(), flags=re.UNICODE).strip()


def find_on_apple(show):
    """Return Apple's podcast id, or None."""
    q = urllib.parse.urlencode({"term": show["title"][:80], "media": "podcast", "entity": "podcast", "limit": 15})
    data = json.loads(get("https://itunes.apple.com/search?" + q))
    feed = norm_feed(show["feed"])
    results = data.get("results", [])
    for r in results:
        if norm_feed(r.get("feedUrl")) == feed:
            return r.get("collectionId") or r.get("trackId")
    t, a = norm_text(show["title"]), norm_text(show.get("author"))
    for r in results:
        if norm_text(r.get("collectionName")) == t and (not a or set(a.split()) & set(norm_text(r.get("artistName")).split())):
            return r.get("collectionId") or r.get("trackId")
    return None


def to_number(s):
    s = s.replace(",", "").strip().upper()
    m = 1000 if s.endswith("K") else 1000000 if s.endswith("M") else 1
    try:
        return int(float(s.rstrip("KM")) * m)
    except ValueError:
        return None


def rating_count(apple_id):
    html = get(f"https://podcasts.apple.com/us/podcast/id{apple_id}")
    for pat in (r'"ratingCount"\s*:\s*(\d+)', r'"reviewCount"\s*:\s*(\d+)', r'"userRatingCount"\s*:\s*(\d+)'):
        m = re.search(pat, html)
        if m:
            return int(m.group(1))
    m = re.search(r"([\d.,]+[KM]?)\s+Ratings?\b", html)
    if m:
        return to_number(m.group(1))
    return 0  # on Apple, no ratings yet


def main():
    today = date.today()
    catalog = json.loads((ROOT / "catalog.json").read_text())["shows"]
    if ONLY:
        catalog = catalog[:ONLY]
    det = json.loads(DETAILS.read_text()) if DETAILS.exists() else {}
    searches = pages = found = 0
    errors = []
    for show in catalog:
        d = det.setdefault(show["id"], {})
        # 1) find it on Apple (retry the not-found ones monthly)
        if "apple" not in d or (d["apple"] is None and d.get("searched", "") < str(today - timedelta(days=RETRY_MISSING_DAYS))):
            if searches >= SEARCH_BUDGET:
                continue
            try:
                d["apple"] = find_on_apple(show)
                d["searched"] = str(today)
                found += bool(d["apple"])
            except Exception as e:
                errors.append(f"search {show['id']}: {e}")
                if "429" in str(e):
                    time.sleep(60)
            searches += 1
            time.sleep(3.2)
        # 2) read its rating count about once a week
        if d.get("apple") and d.get("checked", "") < str(today - timedelta(days=REFRESH_DAYS - 1)) and pages < PAGE_BUDGET:
            try:
                n = rating_count(d["apple"])
                if n is not None:
                    d["ratings"] = n
                    d["checked"] = str(today)
            except Exception as e:
                errors.append(f"page {show['id']}: {e}")
            pages += 1
            time.sleep(0.8)
    known = {k for k in (s["id"] for s in json.loads((ROOT / "catalog.json").read_text())["shows"])}
    det = {k: v for k, v in det.items() if k in known}
    DETAILS.write_text(json.dumps(det, ensure_ascii=False, separators=(",", ":"), sort_keys=True))
    pop = {k: v["ratings"] for k, v in det.items() if v.get("ratings")}
    # Owner pins: always first in the Popular order, in this order.
    top = max(pop.values(), default=0)
    for i, k in enumerate(reversed(PINNED)):
        if k in known:
            pop[k] = top + 1 + i
    OUT.write_text(json.dumps(pop, separators=(",", ":"), sort_keys=True))
    on_apple = sum(1 for v in det.values() if v.get("apple"))
    looked = sum(1 for v in det.values() if "apple" in v)
    titles = {s["id"]: s["title"] for s in json.loads((ROOT / "catalog.json").read_text())["shows"]}
    top = sorted(pop.items(), key=lambda x: -x[1])[:30]
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text("\n".join([
        f"# Podcast popularity (Apple Podcasts ratings), {today}", "",
        f"- Looked up so far: {looked} of {len(titles)} podcasts; found on Apple: {on_apple}; with ratings: {len(pop)}",
        f"- This run: {searches} searches ({found} found), {pages} pages read, {len(errors)} errors", "",
        "## Most popular", ""] + [f"{i+1}. {titles.get(k, k)}: {n:,} ratings" for i, (k, n) in enumerate(top)] +
        (["", "## Errors (first 10)", ""] + [f"- {e}" for e in errors[:10]] if errors else [])) + "\n")
    print(REPORT.read_text())


if __name__ == "__main__":
    main()
