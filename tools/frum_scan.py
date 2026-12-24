#!/usr/bin/env python3
"""Daily safety scan of the Jewdio catalog. Writes reports/frum-scan.md.

Flags podcasts that may not belong: non-Orthodox (Reform, Conservative, women
rabbis, Hadar, Pardes...), Christian / missionary / Hebrew Roots, LGBT
advocacy, not Jewish at all, and women-hosted podcasts that are not in the
Women section. Podcasts already decided (blocked or moved to Women in
index.html, or marked fine in tools/frum_reviewed.json) are left out, so the
report only lists new things to check. Nothing is changed automatically.
"""
import glob, json, os, re, time, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEM = r"(?:Sharon|Nicole|Aliza|Sarah|Sara|Rachel|Rebecca|Deborah|Susan|Lisa|Laura|Jill|Amy|Ruth|Naomi|Miriam|Elana|Ilana|Dana|Rena|Debra|Julie|Jennifer|Michelle|Angela|Karen|Barbara|Diane|Shira|Tamar|Avital|Jessica|Hannah|Leah|Elyse|Lauren|Rachael|Toba|Sandy|Andrea|Danya|Marcia|Melissa|Pamela|Esther|Sue|Ellen|Joy|Beth|Shoshana|Ayelet|Yael|Dina|Rivka|Mira|Nina|Gila|Judith|Sari|Lia|Lila|Emily|Anne|Ann|Rose|Jordie|Adina|Jacqueline|Valerie|Stephanie|Abby|Abigail|Caryn|Carol|Erica|Erika|Heather|Hillary|Jane|Joanna|Katie|Kim|Lori|Lynn|Margaret|Mara|Marla|Meg|Molly|Natalie|Patricia|Paula|Robin|Sally|Shari|Sheila|Stacy|Tracy|Wendy|Zoe|Zahavit|Lea|Leora|Suzanne|Edith|Alissa)"
CHECKS = [
    ("Woman rabbi or cantor (not Orthodox)", re.compile(r"\b(?:Rabbi|Cantor|Hazzan|Rabba|Rabbah|Maharat|Rabbanit_X)\s+(?:Dr\.\s+)?" + FEM + r"\b")),
    ("Non-Orthodox movement", re.compile(r"\b(?:Reform Juda|Reform movement|Reform rabbi|Reform synagogue|Reconstructionist|Conservative Juda|Conservative movement|Jewish Renewal|Hadar|Hebrew Union|Jewish Theological|Union for Reform|URJ|USCJ|Rabbinical Assembly|Humanistic Juda|Secular Juda|interfaith|Interfaith|egalitarian|Egalitarian|partnership minyan|Women of the Wall|Open Orthodox|Yeshivat Maharat|Pardes Institute|Valley Beit Midrash|non-denominational|pluralistic|Pluralistic)\b")),
    ("Christian / missionary", re.compile(r"\b(?:Jesus|Christ\b|Christian(?!s? (?:Zionist|friends))|Yahuah|Yahweh|Messianic Jew|Messianic congregation|Gospel|church service|New Testament|Trinity|Pastor|evangeli|Jews for Jesus|Hebrew Roots|Apostle Paul|Saint Paul|Book of Acts)")),
    ("LGBT", re.compile(r"\b(?:LGBT|LGBTQ|queer|Queer|transgender|Transgender|lesbian|Lesbian|same-sex|nonbinary|non-binary)\b")),
    ("Temple / sermon (often Reform or Conservative)", re.compile(r"\b(?:Temple (?:Israel|Emanuel|Beth|Sinai|Shalom|Emanu-El)|Shabbat Sermon|Kol Nidre[i]? sermon|High Holy Day sermon)\b")),
]
JEWISH = re.compile(r"[\u0590-\u05FF]|\b(?:torah|rabbi|rav|rebbe|rebbetzin|parsh|parash|hashem|shabbos|shabbat|jew|jewish|judaism|israel|tanya|daf|halach|chassid|hasid|chasid|yom|pesach|purim|chanuk|hanuk|sukk|succ|shavu|rosh|mitzv|chumash|talmud|gemara|mishna|tehillim|kabbal|moshiach|mashiach|hebrew|yiddish|kosher|bitachon|emun|tefil|daven|shul|yeshiva|chabad|breslov|frum|teshuva|elul|megill|tzad|sefer|seforim|midrash|zohar|rambam|rashi|chesed|tzedak|mussar|musar|hashkafa|shidduch|chinuch|shalom|eretz|holocaust|antisemit|zion|shiur|dvar|kollel)")
WOMAN_HOST = re.compile(r"(?:^|[\s,&|(])(?:Mrs\.?|Rebbetzin|Morah|Chaya|Rivka|Rivky|Sarah|Sara|Sury|Leah|Rochel|Rachel|Miriam|Esther|Chana|Chani|Devorah|Malka|Malky|Shaindy|Mushky|Chavie|Chava|Faigy|Feige|Gitty|Goldy|Hindy|Tzipora|Yehudis|Batsheva|Bassy|Basya|Perel|Penina|Shoshana|Shira|Tova|Tamar|Naomi|Nechama|Elisheva|Ahuva|Aviva|Ayelet|Adina|Atara|Avital|Batya|Dina|Fraidy|Frumie|Gila|Hadassah|Ilana|Libby|Mindy|Michal|Orit|Rena|Rikki|Ruchie|Ruth|Sima|Tehilla|Yael|Zahava|Raizy|Yitty|Shifra|Toby|Kayla|Leora|Mira|Tali|Yaffa|Jessica|Jennifer|Lisa|Laura|Michelle|Melissa|Nicole|Rebecca|Emily|Hannah|Anna|Ashley|Elizabeth|Deborah|Debbie|Allison|Julie|Lauren|Molly|Natalie|Samantha|Tanya|Tracy|Wendy|Heather|Helen|Kylie|Danielle)\b")


def app_lists():
    html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    block = set(json.loads(re.search(r"KA_BLOCK_SHOWS=new Set\((\[.*?\])\)", html).group(1)))
    women = set(json.loads(re.search(r"KA_WOMEN_SHOWS=(\{.*?\});", html).group(1)))
    return block, women


def main():
    shows = json.load(open(os.path.join(ROOT, "episodes.json")))["shows"]
    cat = {s["id"]: s for s in shows}
    block, women = app_lists()
    try:
        reviewed = json.load(open(os.path.join(ROOT, "tools", "frum_reviewed.json")))
    except Exception:
        reviewed = {}
    ok = set(reviewed.get("ok", [])); host_ok = set(reviewed.get("not_woman_host", []))
    flags = collections.defaultdict(lambda: collections.defaultdict(list))
    for sid, s in cat.items():
        if sid in block:
            continue
        info = " | ".join([s.get("title", ""), s.get("author", ""), s.get("description", "")])
        for name, rx in CHECKS:
            m = rx.search(info)
            if m:
                flags[sid][name].append("(podcast info) " + m.group(0))
    meta_path = os.path.join(ROOT, "search", "meta.json")
    total, jewish = collections.Counter(), collections.Counter()
    if os.path.exists(meta_path):
        idx = json.load(open(meta_path))["shows"]
        for f in glob.glob(os.path.join(ROOT, "search", "t", "*.json")):
            for row in json.load(open(f)):
                sid = idx[row[0]]
                if sid in block or sid not in cat:
                    continue
                total[sid] += 1
                if JEWISH.search(row[1].lower()):
                    jewish[sid] += 1
                for name, rx in CHECKS:
                    m = rx.search(row[1])
                    if m and len(flags[sid][name]) < 4:
                        flags[sid][name].append(row[1][:110])
    lines = [f"# Jewdio safety scan — {time.strftime('%Y-%m-%d')}", "",
             "Automatic list of podcasts to check. Nothing was changed. Decide each one: block it, move it to Women, or mark it fine in tools/frum_reviewed.json.", ""]
    def strong(f):
        n = sum(len(v) for v in f.values())
        return any("(podcast info)" in e for v in f.values() for e in v) or len(f) >= 2 or n >= 4
    nf = [(sid, f) for sid, f in flags.items() if f and sid not in ok and strong(f)]
    nf.sort(key=lambda x: -sum(len(v) for v in x[1].values()))
    lines += [f"## Possibly not frum or not appropriate ({len(nf)})", ""]
    for sid, f in nf:
        s = cat[sid]
        lines.append(f"- **{s.get('title','')}** — {s.get('author','')} (`{sid}`)")
        for name, ex in f.items():
            lines.append(f"  - {name}: " + " · ".join(e.replace('|', '/') for e in ex[:3]))
    nj = []
    for sid, n in total.items():
        s = cat[sid]
        info = (s.get("title", "") + " " + s.get("author", "") + " " + s.get("description", "")).lower()
        if sid not in ok and jewish[sid] / n < 0.1 and not JEWISH.search(info):
            nj.append(sid)
    lines += ["", f"## Possibly not Jewish at all ({len(nj)})", ""]
    for sid in nj:
        s = cat[sid]
        lines.append(f"- **{s.get('title','')}** — {s.get('author','')} (`{sid}`): {(s.get('description') or '')[:140]}")
    wh = [sid for sid, s in cat.items() if sid not in block and sid not in women and sid not in host_ok
          and s.get("audience") != "women" and s.get("category") != "Kids" and WOMAN_HOST.search(s.get("author") or "")]
    lines += ["", f"## Possibly woman-hosted but not in Women ({len(wh)})", ""]
    for sid in wh:
        s = cat[sid]
        lines.append(f"- **{s.get('title','')}** — {s.get('author','')} (`{sid}`)")
    os.makedirs(os.path.join(ROOT, "reports"), exist_ok=True)
    open(os.path.join(ROOT, "reports", "frum-scan.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"frum scan: {len(nf)} possibly not frum, {len(nj)} possibly not Jewish, {len(wh)} possibly woman-hosted")


if __name__ == "__main__":
    main()
