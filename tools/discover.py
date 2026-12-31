#!/usr/bin/env python3
"""Weekly finder for NEW podcasts, with a very strict frum filter.

Searches Apple Podcasts for frum topics, skips anything already in the
catalog or on the do-not-list, reads each new feed, and keeps it only if
it is clearly frum (Orthodox) Torah content:
  - blocked at once for anything Christian or Messianic, Reform,
    Conservative, Reconstructionist, Renewal, secular or interfaith,
    women rabbis, or Kabbalah Centre style content;
  - must show strong frum signs (shiur, daf, halacha, chassidus, yeshiva,
    a Rabbi as host, and so on), in the podcast AND in its episodes.

Nothing is added on its own. The results go to reports/new-podcasts.md
and, when there are good ones, into catalog.json on a branch, opened as a
pull request for the owner to approve.

Usage: discover.py [--write] [--max-search N]
"""
import argparse, json, re, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = {"User-Agent": "Mozilla/5.0 (Jewdio weekly finder; +https://jewdio.app)"}
IT = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"

TERMS = """daf yomi|parsha|parshas hashavua|shiur|shiurim|halacha|halachos|chassidus|tanya|gemara|mishna|mishnayos|
rambam|mussar|hashkafa|emunah|bitachon|tehillim|torah shiur|yeshiva|kollel|chabad|breslov|rebbe|sichos|maamar|
nach yomi|shulchan aruch|mishna berura|chumash|rashi|kabbalah torah|chinuch|shalom bayis|tefillah|kashrus|shabbos|
yom tov|jewish history rabbi|frum|orthodox jewish|torah podcast|rabbi shiur|dvar torah|zohar|navi|megillah|pirkei avos""".replace("\n", "").split("|")

# Checked against the podcast's own name, author and description.
BLOCK = [
    # Christian / Messianic
    r"\bjesus\b", r"\bchrist\b", r"\bchristian", r"\byeshua\b(?![sh]|\s+hashem)", r"\byahshua\b", r"\bmessianic\b(?!\s+(?:era|age|times|redemption|days|period|vision|hope|idea|ideal|future|king|dream|world))", r"\bnew testament\b",
    r"\bnew covenant\b", r"\bbrit hadash", r"\bgospel", r"\bchurch\b", r"\bpastor\b", r"\bapostle",
    r"\bborn again\b", r"\btrinity\b", r"\bholy spirit\b", r"\bhebrew roots\b", r"\bbelievers\b", r"\bevangel",
    r"\bministr(?:y|ies)\b", r"\byhwh\b", r"\byahweh\b", r"\bjehovah\b", r"\blord and savior\b",
    r"\btorah observant\b", r"\bgentile believers?\b",
    # Reform / Conservative / other non-Orthodox, other religions
    r"\breform judaism\b", r"\breform jew", r"\breform rabbi\b", r"\breform (?:temple|congregation|synagogue)\b",
    r"\bconservative judaism\b", r"\bconservative (?:movement|rabbi|synagogue|congregation)\b", r"\breconstructionist\b",
    r"\bjewish renewal\b", r"\bhumanistic\b", r"\binterfaith\b", r"\binter-faith\b", r"\bpluralis", r"\bpost-denominational\b",
    r"\btrans-denominational\b", r"\bunion for reform\b", r"\bhebrew union college\b", r"\bjewish theological seminary\b",
    r"\bkabbalah centre\b", r"\bkabbalah center\b", r"\batheis", r"\blgbt", r"\bqueer\b", r"\bwomen rabbis?\b",
    r"\brabbi (?:sarah|rachel|amy|jill|lisa|susan|deborah|debra|laura|julie|jennifer|elana|naomi|ruth|miriam|rebecca|hannah|abby|leah|dina|shira|tamar)\b",
    r"\btemple (?:beth|emanu|israel|sinai|shalom|judea)", r"\bmuslim\b", r"\bislam", r"\bhalal\b", r"\bbuddh", r"\bhindu",
    r"\bpardes institute\b", r"\bmaharat\b", r"\bopen orthodox", r"\byeshivat hadar\b", r"\begalitarian\b", r"\bpartnership minyan\b",
    r"\blimmud\b", r"\bhillel international\b", r"\bjewish federation\b", r"\bshtiebel of south philadelphia\b", r"\bsouth philadelphia shtiebel\b",
    r"\btarot\b", r"\bastrolog",
]
BLOCK_RX = re.compile("|".join(BLOCK), re.I)
# Checked against episodes: only words that mean Christian / Messianic teaching.
EP_BLOCK_RX = re.compile(r"\bmessianic (?:jew|congregation|believer|faith|movement)|\bin yeshua\b|\byeshua (?:is|said|the messiah)\b|\bnew testament\b|\bbrit hadash|\bgospel of\b|\bpastor\b|\b(?:romans|hebrews|galatians|colossians|ephesians|corinthians) \d|"
                         r"\bborn again\b|\blord and savior\b|\bholy spirit\b|\bhebrew roots\b|\bjesus (?:is|was|said|christ)\b|\bour messiah\b|\bthe apostle\b|"
                         r"\banticrist\w*|\bcristo\b|\bjesucristo\b|\biglesia\b|\bigreja\b|\bel rapto\b|\besp[ií]ritu santo\b|\besp[ií]rito santo\b|\bevangeli\w*|\bpastora?\b|\bap[oó]stol\w*", re.I)

FRUM = [
    (r"\b(?:rabbi|rav|harav|hagaon|r')\s+[A-Z]", 2), (r"\bshiur(?:im)?\b", 3), (r"\bdaf yomi\b", 3), (r"\bhalach(?:a|os|ot|ic)\b", 2),
    (r"\bchassidus\b|\bchasidus\b", 3), (r"\btanya\b", 2), (r"\bgemara\b|\btalmud\b", 2), (r"\bmishna(?:yos|h)?\b", 2),
    (r"\byeshiva\b|\byeshivas\b", 3), (r"\bkollel\b", 3), (r"\bparsha(?:s|t)?\b|\bparashat\b", 2), (r"\bchumash\b", 2),
    (r"\brambam\b", 2), (r"\bmussar\b", 2), (r"\bhashkafa\b", 3), (r"\bemunah\b|\bbitachon\b", 1), (r"\btehillim\b", 1),
    (r"\bchabad\b|\blubavitch", 3), (r"\bbreslov\b", 3), (r"\bthe rebbe\b|\bsichos?\b|\bmaamar\b", 2), (r"\bshulchan aruch\b|\bmishna berura\b", 3),
    (r"\bshabbos\b|\byom tov\b", 2), (r"\bkashrus\b", 2), (r"\btorah\b", 1), (r"\borthodox union\b|\byutorah\b|\btorah ?anytime\b|\bou torah\b", 3),
    (r"\bhashem\b|\bhakadosh baruch hu\b", 2), (r"\bzt\"?l\b|\bshlit\"?a\b|\bztz\"?l\b", 3), (r"\bbaal shem tov\b", 2), (r"\bfrum\b", 3),
]
FRUM_RX = [(re.compile(p, re.I if not p.startswith(r"\b(?:rabbi") else 0), w) for p, w in FRUM]

WOMEN_RX = re.compile(r"\b(?:Mrs\.?|Rebbetzin|Rebbitzen|Morah|Rabbanit)\s+[A-Z]|\bfor women\b|\bwomen'?s\b|\bladies\b|\bnshei\b|\bbnos\b", re.I)


CATS = [("Kids", r"\bkids\b|\bchildren\b|\bchildren's\b"), ("Chassidus", r"chassidus|chasidus|tanya|chabad|lubavitch|breslov|rebbe|baal shem"),
        ("Halacha", r"halach|shulchan aruch|mishna berura|kashrus"), ("Parsha", r"parsha|parashat|chumash|dvar torah"),
        ("History", r"history"), ("Chinuch", r"chinuch|parenting"), ("Stories", r"\bstor(?:y|ies)\b"),
        ("Hashkafa", r"hashkafa|mussar"), ("Inspiration", r"emunah|bitachon|inspir"), ("Shiurim", r".")]


def frum_enough(i):
    """Strict: strong frum signs in the podcast itself, and in most episodes."""
    return (i["show_score"] >= 4 and i["ep_ratio"] >= 0.5) or (i["show_score"] >= 7 and i["ep_ratio"] >= 0.2) or (i["show_score"] >= 2 and i["ep_ratio"] >= 0.8)


def guess_category(v):
    blob = " ".join([v.get("title", ""), v.get("description", "")]).lower()
    return next(c for c, rx in CATS if re.search(rx, blob))


def get(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def norm_feed(u):
    return re.sub(r"^https?://(www\.)?", "", (u or "").strip().lower()).rstrip("/")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48] or "podcast"


def text(el, tag):
    x = el.find(tag)
    return (x.text or "").strip() if x is not None and x.text else ""


def strip_html(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def score_feed(xml):
    root = ET.fromstring(xml)
    ch = root.find("channel")
    if ch is None:
        return None
    title = text(ch, "title"); author = text(ch, IT + "author")
    desc = strip_html(text(ch, "description") or text(ch, IT + "summary"))
    items = ch.findall("item")
    eps = [(text(i, "title"), strip_html(text(i, "description") or text(i, IT + "summary"))[:400]) for i in items[:40]]
    audio = sum(1 for i in items if i.find("enclosure") is not None)
    blob_show = " ".join([title, author, desc])
    blob_eps = " ".join(t + " " + d for t, d in eps)
    bad = BLOCK_RX.search(blob_show)
    ep_bad = [EP_BLOCK_RX.search(t + " " + d) for t, d in eps]
    ep_bad = [m for m in ep_bad if m]
    if not bad and len(ep_bad) >= 3 and len(ep_bad) >= 0.2 * len(eps):
        bad = ep_bad[0]
    show_score = sum(w for rx, w in FRUM_RX if rx.search(blob_show))
    ep_hits = sum(1 for t, d in eps if any(rx.search(t + " " + d) for rx, w in FRUM_RX if w >= 2))
    ep_ratio = ep_hits / max(1, len(eps))
    women = bool(WOMEN_RX.search(blob_show)) or sum(1 for t, d in eps if WOMEN_RX.search(t)) >= max(2, len(eps) // 3)
    return {"title": title, "author": author, "description": desc[:300], "episodes": len(items), "audio": audio,
            "blocked": bad.group(0) if bad else "", "show_score": show_score, "ep_ratio": round(ep_ratio, 2),
            "women": women, "last": text(items[0], "pubDate") if items else ""}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="add the accepted podcasts to catalog.json")
    ap.add_argument("--max-search", type=int, default=len(TERMS))
    a = ap.parse_args()
    cat = json.loads((ROOT / "catalog.json").read_text())
    dnl = json.loads((ROOT / "do_not_list.json").read_text())
    known_feeds = {norm_feed(s.get("feed")) for s in cat["shows"]}
    known_ids = {s["id"] for s in cat["shows"]} | set(dnl.get("shows", []))
    blocked_feeds = set()
    found = {}
    for term in TERMS[: a.max_search]:
        q = urllib.parse.urlencode({"term": term, "media": "podcast", "limit": 200, "country": "US"})
        try:
            res = json.loads(get("https://itunes.apple.com/search?" + q)).get("results", [])
        except Exception as e:
            print("search failed:", term, e, file=sys.stderr); time.sleep(4); continue
        for r in res:
            f = r.get("feedUrl")
            if not f or norm_feed(f) in known_feeds or norm_feed(f) in blocked_feeds:
                continue
            found.setdefault(norm_feed(f), {"feed": f, "apple": r.get("collectionName", ""), "artist": r.get("artistName", ""), "term": term})
        time.sleep(3.2)  # Apple allows about 20 searches a minute
    print(len(found), "podcasts not in the catalog yet", file=sys.stderr)
    accepted, rejected = [], []
    for k, v in found.items():
        try:
            info = score_feed(get(v["feed"]))
        except Exception as e:
            rejected.append((v, "feed could not be read")); continue
        if not info:
            rejected.append((v, "not a podcast feed")); continue
        v.update(info)
        if info["blocked"]:
            rejected.append((v, "blocked word: " + info["blocked"])); continue
        if info["audio"] < 3:
            rejected.append((v, "fewer than 3 episodes")); continue
        if not frum_enough(info):
            rejected.append((v, f"not clearly frum (signs {info['show_score']}, episodes {info['ep_ratio']:.0%})")); continue
        accepted.append(v)
    accepted.sort(key=lambda v: -v["show_score"])
    added = []
    if a.write and accepted:
        for v in accepted:
            sid = slug(v["title"])
            base, n = sid, 2
            while sid in known_ids:
                sid = f"{base}-{n}"; n += 1
            known_ids.add(sid)
            cat["shows"].append({"id": sid, "title": v["title"], "author": v["author"], "feed": v["feed"],
                                 "category": guess_category(v), "audience": "women" if v["women"] else "both", "new_from_finder": time.strftime("%Y-%m-%d")})
            added.append((sid, v))
        (ROOT / "catalog.json").write_text(json.dumps(cat, ensure_ascii=True))
    rep = [f"# New podcasts found ({time.strftime('%Y-%m-%d')})", "",
           f"Searched Apple Podcasts for {a.max_search} frum topics. {len(found)} podcasts were not in Jewdio yet.",
           f"**{len(accepted)} passed the strict frum check**, {len(rejected)} were left out.", "",
           "## Passed (added for review in this pull request)" if a.write else "## Passed", ""]
    for v in accepted:
        rep.append(f"- **{v['title']}** by {v['author'] or '?'} ({v['episodes']} episodes{', Women' if v['women'] else ''}). Signs {v['show_score']}, frum episodes {v['ep_ratio']:.0%}. {v['description'][:160]}")
    rep += ["", "## Left out", ""]
    for v, why in sorted(rejected, key=lambda x: x[1])[:400]:
        rep.append(f"- {v.get('title') or v.get('apple')} ({v.get('author') or v.get('artist')}): {why}")
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "new-podcasts.md").write_text("\n".join(rep) + "\n")
    print(json.dumps({"found": len(found), "accepted": len(accepted), "rejected": len(rejected), "added": len(added)}))


if __name__ == "__main__":
    main()
