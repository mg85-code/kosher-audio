#!/usr/bin/env python3
"""Deploy check: the GitHub catalog must not be smaller than live, except for
podcasts the owner put on the do-not-list (those are meant to go).
Usage: catalog_not_smaller.py LIVE_TOTALS LIVE_EPISODES"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
live = json.load(open(sys.argv[1])); live_eps = json.load(open(sys.argv[2]))
dnl = set(json.load(open(ROOT / "do_not_list.json")).get("shows", []))
gone = [s for s in live_eps["shows"] if s["id"] in dnl]
want = {"shows": live["shows"] - len(gone), "episodes": live["episodes"] - sum(s.get("episode_count", 0) for s in gone)}
ours = json.load(open(ROOT / "catalog-totals.json"))
print("live", live, "minus do-not-list", len(gone), "podcasts ->", want, "| github", ours)
missing = {s["id"] for s in live_eps["shows"] if s["id"] not in dnl} - {s["id"] for s in json.load(open(ROOT / "episodes.json"))["shows"]}
if missing: print("missing podcasts:", sorted(missing)[:20])
sys.exit(0 if not missing and ours["shows"] >= want["shows"] and ours["episodes"] >= want["episodes"] else 1)
