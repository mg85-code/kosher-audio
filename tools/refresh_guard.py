#!/usr/bin/env python3
"""Safety check after tools/build_episodes.py.

Usage: refresh_guard.py BASELINE_EPISODES_JSON BASELINE_TOTALS_JSON
- Keeps the baseline (live) title, author and cover for every podcast, so a
  refresh never undoes a hand fix. Lists every one it kept.
- Fails (exit 1) if any podcast disappeared or the totals dropped.
"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
base = json.load(open(sys.argv[1]))
base_totals = json.load(open(sys.argv[2]))
new = json.load(open(ROOT / "episodes.json"))
# Podcasts on the owner's do-not-list are meant to disappear: leave them out of the baseline.
dnl = set(json.load(open(ROOT / "do_not_list.json")).get("shows", []))
gone_eps = sum(s.get("episode_count", 0) for s in base["shows"] if s["id"] in dnl)
gone_shows = sum(1 for s in base["shows"] if s["id"] in dnl)
base_totals = {"episodes": base_totals["episodes"] - gone_eps, "shows": base_totals["shows"] - gone_shows}
bshows = {s["id"]: s for s in base["shows"] if s["id"] not in dnl}
kept = []
for s in new["shows"]:
    b = bshows.get(s["id"])
    if not b:
        continue
    for k in ("title", "author", "image"):
        if b.get(k) and s.get(k) != b[k]:
            kept.append(f"{s['id']}: {k}")
            s[k] = b[k]
    if b.get("hidden"):
        s["hidden"] = True
raw = json.dumps(new, ensure_ascii=False, separators=(",", ":"))
(ROOT / "episodes.json").write_text(raw, encoding="utf-8")
totals = json.load(open(ROOT / "catalog-totals.json"))
missing = sorted(set(bshows) - {s["id"] for s in new["shows"]})
print(f"baseline {base_totals}  now {totals}")
print(f"kept live title/author/cover on {len(kept)} fields")
for k in kept[:400]:
    print("  kept", k)
ok = True
if missing:
    print(f"ABORT: {len(missing)} podcasts would disappear: {missing[:20]}"); ok = False
if totals["shows"] < base_totals["shows"]:
    print("ABORT: fewer podcasts than live"); ok = False
if totals["episodes"] < base_totals["episodes"]:
    print(f"ABORT: {base_totals['episodes'] - totals['episodes']} fewer episodes than live"); ok = False
sys.exit(0 if ok else 1)
