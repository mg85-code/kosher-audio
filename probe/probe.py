# Dry run: parse each new podcast with the real builder and report what would be added.
import json, sys
sys.path.insert(0, "probe")
import build_episodes as B
cat = json.load(open("probe/catalog.json"))["shows"]
new = cat[-31:]
out = []
for s in new:
    parsed, err = B.load_one(s, limit=None)
    if not parsed:
        out.append({"id": s["id"], "error": str(err)[:200]}); continue
    eps = parsed["episodes"]
    women = [e["title"] for e in eps if any(k.lower() in e["title"].lower() for k in s.get("women_titles", []))]
    out.append({"id": s["id"], "title": parsed["title"], "image": bool(parsed["image"]), "eps": len(eps),
                "newest": eps[0]["date"] if eps else "", "women": len(women), "women_sample": women[:4],
                "sample": [e["title"][:80] for e in eps[:3]]})
json.dump(out, open("probe-out.json", "w"), ensure_ascii=False, indent=1)
print("done")
