#!/usr/bin/env python3
"""Kosher Audio episode pipeline.

Reads catalog.json (curated list of frum podcast RSS feeds), fetches every
feed, parses the latest episodes per show, and writes episodes.json next to
the app (repo root) in the shape the static app loads:

{
  "generated": "2026-12-05T...",
  "shows": [ {id, title, author, description, image, feed, category, audience,
              episodes: [{id, title, description, audio, duration, date, image}]} ]
}

One bad feed never breaks the build: failures are logged and that show is
skipped (or kept with zero episodes if it has none parseable).

Daily refresh: run this script once a day (cron / GitHub Action) and commit
the regenerated episodes.json:
    python3 tools/build_episodes.py
"""
import hashlib, json, time, re, sys, html, urllib.request, xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "catalog.json"
OUT = ROOT / "episodes.json"
MAX_EPISODES = 5
UA = {"User-Agent": "Mozilla/5.0 (KosherAudio/1.0; +https://mg85-code.github.io/kosher-audio/)"}
IT = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"

def stable_id(g):
    return int(hashlib.sha1(g.encode('utf-8')).hexdigest()[:12], 16) % 10**10

def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def clean(text, limit):
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    # Drop timestamp tracklists ("00:00 - Intro 04:12 - Topic ...") that some
    # feeds paste into descriptions; they render as noise in the app.
    if len(re.findall(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", text)) >= 3:
        text = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", text)
        text = re.sub(r"(?i)\b\d{1,2}[AB]\b", " ", text)  # "18B" style segment labels
        text = re.sub(r"\s*[-–—|/]+\s*", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        # If what is left is a word soup of short fragments, drop it entirely.
        words = text.split()
        if words and sum(len(w) for w in words) / len(words) < 3.5:
            return ""
    return text[:limit]

def txt(el, tag):
    n = el.find(tag) if el is not None else None
    return (n.text or "").strip() if n is not None and n.text else ""

def parse_duration(raw):
    if not raw:
        return 0
    raw = raw.strip()
    try:
        if ":" in raw:
            parts = [int(p) for p in raw.split(":")]
            s = 0
            for p in parts:
                s = s * 60 + p
            return s
        return int(float(raw))
    except Exception:
        return 0

def parse_feed(data, show):
    root = ET.fromstring(data)
    ch = root.find("channel")
    if ch is None:
        raise ValueError("no channel element")
    title = txt(ch, "title") or show.get("title", "")
    author = txt(ch, IT + "author") or show.get("author", "")
    desc = clean(txt(ch, "description") or txt(ch, IT + "summary") or show.get("description", ""), 600)
    image = show.get("image", "")
    if not image:
        im = ch.find("image")
        if im is not None:
            image = txt(im, "url")
    if not image:
        n = ch.find(IT + "image")
        if n is not None:
            image = n.get("href", "")
    episodes = []
    for it in ch.findall("item"):
        enc = it.find("enclosure")
        if enc is None:
            continue
        url = enc.get("url", "")
        typ = enc.get("type", "")
        if not url or not (typ.startswith("audio") or url.split("?")[0].lower().endswith((".mp3", ".m4a", ".aac", ".ogg"))):
            continue
        date = ""
        pd = txt(it, "pubDate")
        if pd:
            try:
                date = parsedate_to_datetime(pd).date().isoformat()
            except Exception:
                date = ""
        ep_img = image
        n = it.find(IT + "image")
        if n is not None and n.get("href"):
            ep_img = n.get("href")
        guid = txt(it, "guid") or url
        episodes.append({
            "id": f"{show['id']}:{stable_id(guid)}",
            "title": clean(txt(it, "title"), 200) or "Untitled episode",
            "description": clean(txt(it, "description") or txt(it, IT + "summary"), 400),
            "audio": url,
            "duration": parse_duration(txt(it, IT + "duration")),
            "date": date,
            "image": ep_img,
        })
        if len(episodes) >= MAX_EPISODES:
            break
    return {
        "id": show["id"],
        "title": title,
        "author": author,
        "description": desc,
        "image": image,
        "feed": show["feed"],
        "category": show["category"],
        "audience": show["audience"],
        "episodes": episodes,
    }

def load_one(show):
    last = None
    for attempt in range(4):
        try:
            data = fetch(show["feed"], timeout=40)
            parsed = parse_feed(data, show)
            if not parsed["episodes"]:
                raise ValueError("no audio episodes parsed")
            return parsed, None
        except Exception as e:
            last = e
            time.sleep(2 + attempt * 4)
    return None, last

def main():
    from concurrent.futures import ThreadPoolExecutor
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    prev = {}
    try:
        for p in json.loads(OUT.read_text(encoding="utf-8")).get("shows", []):
            prev[p["id"]] = p
    except Exception:
        pass
    shows_out, failed = [], []
    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(load_one, catalog["shows"]))
    for show, (parsed, err) in zip(catalog["shows"], results):
        if parsed:
            shows_out.append(parsed)
            print(f"OK   {parsed['title'][:55]:55} eps={len(parsed['episodes'])}")
        elif show["id"] in prev:
            shows_out.append(prev[show["id"]])  # keep last good copy
            print(f"STALE {show.get('title', show['id'])[:55]:55} :: {err}")
        else:
            failed.append({"id": show["id"], "feed": show["feed"], "error": str(err)[:160]})
            print(f"FAIL {show.get('title', show['id'])[:55]:55} :: {err}")
    from datetime import datetime, timezone
    payload = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "shows": shows_out, "failed": failed}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    total_eps = sum(len(s["episodes"]) for s in shows_out)
    print(f"\nWrote {OUT} : {len(shows_out)} shows, {total_eps} episodes, {len(failed)} failed")

if __name__ == "__main__":
    main()
