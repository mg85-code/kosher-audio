import json, re, time, urllib.parse, urllib.request, xml.etree.ElementTree as ET
UA = {"User-Agent": "Mozilla/5.0 (KosherAudio/1.0)"}
def get(url, t=25):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=t) as r:
        return r.read()
def feedinfo(url):
    try:
        root = ET.fromstring(get(url, 40)); ch = root.find("channel"); items = ch.findall("item")
        it = lambda e, tag: (e.findtext(tag) or "").strip()
        IT = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
        return {"feed": url, "title": it(ch, "title"), "author": it(ch, IT + "author"), "count": len(items),
                "desc": re.sub(r"<[^>]+>", " ", it(ch, "description"))[:400],
                "cats": [c.get("text") for c in ch.findall(IT + "category")],
                "latest": it(items[0], "pubDate") if items else "",
                "audio": bool(items and items[0].find("enclosure") is not None),
                "titles": [it(i, "title")[:110] for i in items[:40]]}
    except Exception as e:
        return {"feed": url, "error": str(e)[:200]}
out = {"terms": {}, "feeds": []}
for term in [l.strip() for l in open("probe/terms.txt") if l.strip()]:
    try:
        res = json.loads(get("https://itunes.apple.com/search?media=podcast&limit=6&term=" + urllib.parse.quote(term)))["results"]
    except Exception as e:
        out["terms"][term] = [{"error": str(e)[:200]}]; continue
    out["terms"][term] = [{"apple": r.get("collectionId"), "name": r.get("collectionName"), "artist": r.get("artistName"), "feedUrl": r.get("feedUrl"), "n": r.get("trackCount")} for r in res]
    time.sleep(1.5)
import os
if os.path.exists("probe/ids.txt"):
    ids = [l.strip() for l in open("probe/ids.txt") if l.strip()]
    res = json.loads(get("https://itunes.apple.com/lookup?id=" + ",".join(ids)))["results"]
    out["terms"]["ids"] = [{"apple": r.get("collectionId"), "name": r.get("collectionName"), "artist": r.get("artistName"), "feedUrl": r.get("feedUrl"), "n": r.get("trackCount")} for r in res]
for f in [l.strip() for l in open("probe/feeds.txt") if l.strip()]:
    out["feeds"].append(feedinfo(f))
seen = set()
for cands in out["terms"].values():
    for c in cands[:4]:
        u = c.get("feedUrl")
        if u and u not in seen:
            seen.add(u); c["info"] = feedinfo(u)
json.dump(out, open("probe-out.json", "w"), ensure_ascii=False, indent=1)
print("done", len(seen))
