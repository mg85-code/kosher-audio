#!/usr/bin/env python3
"""Refresh the daily five-episode shelf, merge per-show archive shards,
and emit count metadata. Feed outages preserve the last known episodes.

Run with --backfill-dir after tools/census_archives.py to merge publisher
pages without advancing the daily timestamp.
"""
import hashlib, json, time, re, sys, html, urllib.request, xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "catalog.json"
OUT = ROOT / "episodes.json"
MAX_EPISODES = 5
REPORTS = Path(__file__).resolve().parent.parent / "reports"  # same as ROOT / "reports"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from deletions import Planner
ARCHIVE = ROOT / "archives"
TOTALS = ROOT / "catalog-totals.json"
UA = {"User-Agent": "Mozilla/5.0 (KosherAudio/1.0; +https://mg85-code.github.io/kosher-audio/)"}
IT = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"

def stable_id(g):
    return int(hashlib.sha1(g.encode('utf-8')).hexdigest()[:12], 16) % 10**10

def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def unent(s):
    for _ in range(3):
        u = html.unescape(s or "")
        if u == s: break
        s = u
    return re.sub(r"\s+", " ", s or "").strip()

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

def parse_feed(data, show, limit=MAX_EPISODES):
    root = ET.fromstring(data)
    ch = root.find("channel")
    if ch is None:
        raise ValueError("no channel element")
    # Some feeds encode twice ("&amp;amp;"): decode until the text stops changing.
    title = unent(txt(ch, "title") or show.get("title", ""))
    author = unent(txt(ch, IT + "author") or show.get("author", ""))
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
    episodes, seen = [], set()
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
        # Source-specific cutoff: some publishers' older audio is gone
        # (Daily Sicha pre-5786 files 404); never archive dead entries.
        if show.get("min_date") and date and date < show["min_date"]:
            continue
        # Selected-episodes shows: only keep episodes matching keep list
        if show.get("block_episodes"):
            _bt = txt(it, "title") + " " + txt(it, "description")
            if any(k.lower() in _bt.lower() for k in show["block_episodes"]):
                continue
        if show.get("keep_episodes"):
            _t = txt(it, "title")
            if not any(k.lower() in _t.lower() for k in show["keep_episodes"]):
                continue
        ep_img = image
        n = it.find(IT + "image")
        if n is not None and n.get("href"):
            ep_img = n.get("href")
        guid = txt(it, "guid") or url
        key = f"{show['id']}:{stable_id(guid)}"
        if key in seen:
            continue
        seen.add(key)
        episodes.append({
            "id": key,
            "title": clean(txt(it, "title"), 200) or "Untitled episode",
            "description": clean(txt(it, "description") or txt(it, IT + "summary"), 400),
            "audio": url,
            "duration": parse_duration(txt(it, IT + "duration")),
            "date": date,
            "image": ep_img,
        })
        if limit is not None and len(episodes) >= limit:
            break
    return {
        "id": show["id"],
        "title": show.get("title_override", title),
        "author": author,
        "description": desc,
        "image": image,
        "feed": show["feed"],
        "category": show["category"],
        "audience": show["audience"],
        "episodes": episodes,
    }

def load_one(show, limit=MAX_EPISODES):
    last = None
    for attempt in range(4):
        try:
            data = fetch(show["feed"], timeout=40)
            parsed = parse_feed(data, show, limit=limit)
            if not parsed["episodes"]:
                raise ValueError("no audio episodes parsed")
            return parsed, None
        except Exception as e:
            last = e
            if attempt < 3: time.sleep(2 + attempt * 4)
    return None, last

def load_json(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, obj, indent=None):
    raw = json.dumps(obj, ensure_ascii=False, indent=indent, separators=(",", ":") if indent is None else None)
    if path.exists() and path.read_text(encoding="utf-8") == raw:
        return
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(raw, encoding="utf-8")
    tmp.replace(path)


def episode_union(*sources):
    # Earlier sources have the more current metadata; keep source order for
    # same-day entries. The date is useful for the archived catalog, not ID.
    out = {}
    for entries in sources:
        for ep in entries:
            out.setdefault(ep["id"], ep)
    return list(out.values())


def save_archive(show, fresh, before, backfill=(), gone=frozenset()):
    key = show["id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
        raise ValueError("invalid show id")
    path = ARCHIVE / (key + ".json")
    stored = load_json(path, [])
    # Preserve every public episode we've seen even when a publisher's feed
    # rolls forward. The latest-five shelf remains separate and small.
    entries = [ep for ep in episode_union(fresh, backfill, before, stored) if ep["id"] not in gone]
    if show.get("keep_episodes"):
        entries = [ep for ep in entries if any(k.lower() in ep["title"].lower() for k in show["keep_episodes"])]
    if show.get("block_episodes"):
        entries = [ep for ep in entries if not any(k.lower() in (ep["title"]+" "+ep.get("description","")).lower() for k in show["block_episodes"])]
    entries.sort(key=lambda ep: ep["date"], reverse=True)
    # The archive keeps every episode, the newest five included, with its full
    # description and picture. episodes.json stays small for fast startup; the
    # app reads the archive when a podcast or episode is opened.
    latest_ids = {ep["id"] for ep in show["episodes"]}
    older = [ep for ep in entries if ep["id"] not in latest_ids]
    if stored or entries:
        ARCHIVE.mkdir(exist_ok=True)
        write_json(path, entries)
    dated = [ep["date"] for ep in entries if ep["date"]]
    show["episode_count"] = len(entries)
    if dated:
        show["first_episode"] = min(dated)
    return len(older)


def reconcile(shows, drop=frozenset()):
    """Make each show's count match what is actually stored.

    Archive shards and episodes.json can be committed in separate batches; if
    a shard comes from another run, counts drift and the shelf can repeat in
    the archive. This removes duplicates from each shard (the shard keeps the
    shelf episodes too, with full details), sets episode_count to the number of
    distinct episodes, and returns the number of fixes."""
    fixed = 0
    for show in shows:
        path = ARCHIVE / (show["id"] + ".json")
        stored = load_json(path, [])
        shelf_ids = {ep["id"] for ep in show["episodes"]}
        seen, older = set(), []
        for ep in stored:
            if ep["id"] in seen or ep["id"] in drop:
                continue
            seen.add(ep["id"])
            older.append(ep)
        count = len(shelf_ids | seen)
        if older != stored:
            write_json(path, older)
        if older != stored or show.get("episode_count") != count:
            fixed += 1
        show["episode_count"] = count
        dated = [ep["date"] for ep in show["episodes"] + older if ep.get("date")]
        if dated:
            show["first_episode"] = min(dated)
    return fixed


def main():
    import argparse
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timezone
    parser = argparse.ArgumentParser()
    parser.add_argument("--backfill-dir", type=Path, help="Merge records from a publisher-feed archive census")
    parser.add_argument("--dry-run", action="store_true", help="Work out what would be removed and write reports/deletions-test.md. Changes nothing.")
    parser.add_argument("--remove-deleted", action="store_true", help="Actually remove deleted episodes (same as creating the file deletions_enabled).")
    parser.add_argument("--approve-large", action="store_true", help="A person checked: allow a run that removes more than the safety limits.")
    args = parser.parse_args()
    catalog = load_json(CATALOG, {"shows": []})
    previous = load_json(OUT, {"shows": []})
    prev = {p["id"]: p for p in previous["shows"]}
    shows_out, failed = [], []
    if args.backfill_dir:
        results = [(prev.get(show["id"]), None) for show in catalog["shows"]]
    else:
        with ThreadPoolExecutor(max_workers=6) as ex:
            results = list(ex.map(lambda show: load_one(show, limit=None), catalog["shows"]))
    archived = 0
    # ---- Owner deletions: work out everything first, change nothing yet ----
    planner = Planner(datetime.now(timezone.utc).date().isoformat())
    planner.preview = args.dry_run
    plans, all_eps, sizes = {}, {}, {}
    for show, (parsed, err) in zip(catalog["shows"], results):
        key = show["id"]
        if key in planner.dnl["shows"]:
            continue
        full_read = bool(parsed) and err is None and bool(parsed.get("episodes")) and not args.backfill_dir
        if not args.backfill_dir:
            planner.feed_result(key, show.get("title", key), full_read, err)
        known = planner.strip_dnl(key, episode_union(prev.get(key, {}).get("episodes", []), load_json(ARCHIVE / (key + ".json"), [])))
        for ep in known:
            all_eps[ep["id"]] = ep
        sizes[key] = len(known)
        fresh = planner.strip_dnl(key, parsed["episodes"] if parsed else [])
        plans[key] = planner.plan_show(key, show.get("title", key), fresh, known, full_read)
    audio_summary = None if args.backfill_dir else planner.run_audio_checks()
    if not (args.remove_deleted or (ROOT / "deletions_enabled").exists()):
        # Mendel has not approved removals yet: count and report only, remove nothing
        # (the do-not-list still applies, because the owner asked).
        for sid, ids in planner.gone.items():
            for eid in ids:
                planner.pending.setdefault(sid, []).append((eid, all_eps.get(eid, {}).get("title", ""), all_eps.get(eid, {}).get("date", ""), 99))
        planner.gone = {}
    problems = planner.safety(sizes, sum(sizes.values()))
    report = planner.report(all_eps, args.dry_run, audio_summary, problems)
    REPORTS.mkdir(exist_ok=True)
    if args.dry_run:
        (REPORTS / "deletions-test.md").write_text(report, encoding="utf-8")
        print(report)
        return
    if problems and not args.approve_large:
        (REPORTS / "removed-episodes.md").write_text(report, encoding="utf-8")
        print(report)
        raise SystemExit("Safety stop: this run would remove too many episodes. Nothing was changed. Re-run with --approve-large once a person has checked.")
    # ---- Build the catalog ----
    for show, (parsed, err) in zip(catalog["shows"], results):
        key = show["id"]
        if key in planner.dnl["shows"]:
            # Owner asked us never to list this podcast: drop it and its archive.
            (ARCHIVE / (key + ".json")).unlink(missing_ok=True)
            print(f"DNL  {show.get('title', key)[:55]}")
            continue
        gone = planner.gone.get(key, set()) | planner.dnl["episodes"]
        before = [ep for ep in prev.get(key, {}).get("episodes", []) if ep["id"] not in gone]
        fresh = plans.get(key, [])
        source = load_json(args.backfill_dir / (key + ".json"), {}) if args.backfill_dir else {}
        backfill = [ep for ep in source.get("episodes", []) if ep["id"] not in gone]
        if args.backfill_dir and not parsed and backfill:
            parsed = source
            fresh = backfill
        if not parsed and key not in prev:
            failed.append({"id": key, "feed": show["feed"], "error": str(err)[:160]})
            print(f"FAIL {show.get('title', key)[:55]:55} :: {err}")
            continue
        row = {field: value for field, value in (parsed or prev[key]).items()
               if field in {"id", "title", "author", "description", "image", "feed", "category", "audience", "episodes"}}
        if show.get("archive_note"):
            row["archive_note"] = show["archive_note"]
        if show.get("keep_episodes"):
            row["keep_episodes"] = show["keep_episodes"]
        if show.get("block_episodes"):
            row["block_episodes"] = show["block_episodes"]
        if show.get("title_override"):
            row["title"] = show["title_override"]
        _eps = [ep for ep in episode_union(fresh, before) if ep["id"] not in gone]
        if show.get("keep_episodes"):
            _eps = [ep for ep in _eps if any(k.lower() in ep["title"].lower() for k in show["keep_episodes"])]
        if show.get("block_episodes"):
            _eps = [ep for ep in _eps if not any(k.lower() in (ep["title"]+" "+ep.get("description","")).lower() for k in show["block_episodes"])]
        # Women-guest episodes (hidden in the Men section): ids listed in the
        # catalog, plus any episode whose title names a listed woman guest.
        _women = set(show.get("women_episodes") or prev.get(key, {}).get("women_episodes") or [])
        if show.get("women_titles"):
            _women |= {ep["id"] for ep in _eps if any(k.lower() in ep["title"].lower() for k in show["women_titles"])}
        if _women:
            row["women_episodes"] = sorted(_women)
        row["episodes"] = _eps[:MAX_EPISODES]
        if planner.is_hidden(key):
            row["hidden"] = True  # feed gone 14 days: hidden in the app, nothing erased
        archived += save_archive(row, fresh, before, backfill, gone)
        print(f"{'OK   ' if parsed else 'STALE'} {row['title'][:55]:55} eps={len(row['episodes'])} total={row['episode_count']}")
        shows_out.append(row)
    previous_keys = set(prev)
    now_keys = {p["id"] for p in shows_out}
    if (previous_keys - now_keys) - planner.dnl["shows"]:
        raise SystemExit(f"Refusing to remove {len((previous_keys - now_keys) - planner.dnl['shows'])} shows from the episode catalog")
    fixed = reconcile(shows_out, planner.dnl["episodes"] | {e for v in planner.gone.values() for e in v})
    if fixed:
        print(f"Reconciled {fixed} shows with their archive shards")
    # Backfill doesn't imply a successful fresh crawl or move the daily marker.
    generated = previous.get("generated") if args.backfill_dir else datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = {"generated": generated, "shows": shows_out, "failed": failed}
    write_json(OUT, payload)  # compact: smaller download for the app
    total_eps = sum(s["episode_count"] for s in shows_out)
    write_json(TOTALS, {"episodes": total_eps, "shows": len(shows_out)})
    print(f"Wrote {OUT}: {len(shows_out)} shows, {total_eps} episodes ({archived} archived), {len(failed)} failed")
    planner.save_state()
    (REPORTS / "removed-episodes.md").write_text(report, encoding="utf-8")
    print(report)

if __name__ == "__main__":
    main()
